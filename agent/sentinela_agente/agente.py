"""AgenteSentinela (L4) — coordina recolección, envío con cola local y ejecución de órdenes.

Secuencias que implementa: secuencia_cu02_l4_recepcion (ciclo_reporte y, desde
el L6, ciclo_diario con el inventario y las actualizaciones), secuencia_cu02_l4_sin_conexion
(cola local) y secuencia_cu07_l4_ejecucion (ciclo_comandos → seleccionar_ejecutor →
ejecutar_comando, con el aviso de CU08 y su desenlace).
"""
import dataclasses
import logging
import threading
import time

from .almacen_token import AlmacenToken
from .cliente_api import ClienteAPI, ErrorRed, ErrorServidor, TokenRechazado
from .cola_local import ColaLocalLecturas
from .config import ConfiguracionAgente
from .ejecutores import EjecutorAccion, EjecutorInstalacion, EjecutorReinicioApagado, EjecutorSimulado
from .modelo import OrdenComando, ResultadoEjecucion, TipoAccion
from .notificador import NotificadorUsuario
from .recolectores import RecolectorActualizaciones, RecolectorInventario, RecolectorMetricas

log = logging.getLogger("sentinela.agente")

REINTENTO_DIARIO_SEG = 15 * 60  # si el reporte diario no llegó, se reintenta en 15 minutos


class SinEjecutor(Exception):
    pass


class AgenteSentinela:
    def __init__(self, cfg: ConfiguracionAgente, cliente: ClienteAPI | None = None,
                 recolector: RecolectorMetricas | None = None, inventario: RecolectorInventario | None = None,
                 cola: ColaLocalLecturas | None = None, notificador: NotificadorUsuario | None = None,
                 almacen: AlmacenToken | None = None, ejecutores: list[EjecutorAccion] | None = None,
                 actualizaciones: RecolectorActualizaciones | None = None):
        cfg.carpeta_datos.mkdir(parents=True, exist_ok=True)
        self.cfg = cfg
        self.almacen = almacen or AlmacenToken(cfg.carpeta_datos)
        self.cliente = cliente or ClienteAPI(cfg.url_servidor, self.almacen.leer(),
                                             verificar=cfg.certificado_servidor or True)
        self.recolector = recolector or RecolectorMetricas()
        self.inventario = inventario or RecolectorInventario()
        self.actualizaciones = actualizaciones or RecolectorActualizaciones()
        self.cola = cola or ColaLocalLecturas(cfg.carpeta_datos / "cola_local.sqlite3")
        self.notificador = notificador or NotificadorUsuario.para_este_equipo(cfg.segundos_aviso, cfg.segundos_posposicion)
        self.ejecutores = ejecutores or [EjecutorReinicioApagado(cfg.acciones_reales),
                                         EjecutorInstalacion(cfg.acciones_reales), EjecutorSimulado()]
        self.intervalo_reporte_seg = cfg.intervalo_reporte_min * 60
        self._detener = threading.Event()

    # ---- arranque y enrolamiento (CU01) ---------------------------------------
    def iniciar(self) -> None:
        self.notificador.mostrar_icono_bandeja()
        if not self.cliente.token:
            self.enrolar(self.cfg.codigo_enrolamiento)
        proximo_reporte = proximo_sondeo = proximo_diario = 0.0
        while not self._detener.is_set():
            ahora = time.monotonic()
            if ahora >= proximo_reporte:
                self.ciclo_reporte()
                proximo_reporte = ahora + self.intervalo_reporte_seg
            if ahora >= proximo_diario:  # CU02 1a: al iniciar (y enrolarse) y luego cada 24 h
                completo = self.ciclo_diario()
                proximo_diario = ahora + (self.cfg.segundos_ciclo_diario if completo else REINTENTO_DIARIO_SEG)
            if ahora >= proximo_sondeo:
                self.ciclo_comandos()
                proximo_sondeo = ahora + self.cfg.intervalo_comandos_seg
            self._detener.wait(1)

    def detener(self) -> None:
        self._detener.set()

    def enrolar(self, codigo: str) -> bool:
        if not codigo:
            raise SystemExit("Falta el código de enrolamiento (--codigo o SENTINELA_CODIGO_ENROLAMIENTO).")
        datos = self.inventario.leer_hardware()
        token, intervalo_servidor = self.cliente.post_enrolamiento(codigo, datos)
        self.almacen.guardar(token)
        if not self.cfg.intervalo_explicito:
            self.intervalo_reporte_seg = intervalo_servidor * 60
        log.info("Equipo %s enrolado. Reporta cada %g min.", datos.nombre, self.intervalo_reporte_seg / 60)
        return True

    # ---- reporte de métricas (CU02, RF02, RNF04) -------------------------------
    def ciclo_reporte(self) -> None:
        lectura = self.recolector.componer_lectura()
        # Primero se vacía la cola, para que el servidor reciba las lecturas en orden cronológico.
        if self._reenviar_pendientes():
            try:
                self.cliente.post_lectura(lectura)
                log.info("Lectura enviada: CPU %.0f%% · RAM %.0f%%", lectura.uso_cpu, lectura.uso_ram)
                return
            except ErrorRed:
                log.warning("Sin conexión con el servidor: la lectura queda en la cola local.")
            except TokenRechazado:
                self._reenrolar()
        self.cola.encolar(lectura)

    # ---- inventario y actualizaciones (CU02 1a, RF03, RF04) ---------------------
    def ciclo_diario(self) -> bool:
        """Devuelve True si ambos reportes llegaron al servidor."""
        return self.enviar_inventario() & self.enviar_estado_so()

    def enviar_inventario(self) -> bool:
        return self._enviar_reporte("inventario", lambda: self.cliente.post_inventario(self.inventario.leer_inventario()))

    def enviar_estado_so(self) -> bool:
        return self._enviar_reporte("estado de las actualizaciones",
                                    lambda: self.cliente.post_estado_so(self.actualizaciones.leer_estado()))

    def _enviar_reporte(self, nombre: str, enviar) -> bool:
        try:
            enviar()
            log.info("Se envió el %s.", nombre)
            return True
        except TokenRechazado:
            self._reenrolar()
        except (ErrorRed, ErrorServidor) as error:
            log.warning("No se pudo enviar el %s: %s", nombre, error)
        except Exception:  # un fallo al leer el equipo no debe detener el agente
            log.exception("Falló la lectura del %s", nombre)
        return False

    def _reenviar_pendientes(self) -> bool:
        """Devuelve True si la cola quedó vacía."""
        for pendiente in self.cola.pendientes():
            try:
                self.cliente.post_lectura(pendiente)
            except (ErrorRed, TokenRechazado):
                return False
            except ErrorServidor as error:  # lectura rechazada por inválida: no se reintenta para siempre
                log.error("Lectura descartada por el servidor: %s", error)
            self.cola.confirmar_envio(pendiente)
        return True

    def _reenrolar(self) -> None:
        log.warning("El servidor rechazó el token: se intenta enrolar de nuevo (CU02, 3a).")
        self.almacen.borrar()
        self.cliente.token = None
        if self.cfg.codigo_enrolamiento:
            try:
                self.enrolar(self.cfg.codigo_enrolamiento)
            except Exception as error:  # el código pudo cambiar: se sigue encolando
                log.error("No se pudo reenrolar: %s", error)

    # ---- órdenes remotas (CU07, RF08) -------------------------------------------
    def ciclo_comandos(self) -> list[threading.Thread]:
        try:
            ordenes = self.cliente.get_comandos_pendientes()
        except (ErrorRed, TokenRechazado, ErrorServidor) as error:
            log.debug("No se pudieron consultar órdenes: %s", error)
            return []
        hilos = []
        for orden in ordenes:
            # Cada orden corre en su hilo: el aviso de 5 minutos no detiene el envío de lecturas.
            hilo = threading.Thread(target=self.ejecutar_comando, args=(orden,), daemon=True)
            hilo.start()
            hilos.append(hilo)
        return hilos

    def seleccionar_ejecutor(self, t: TipoAccion) -> EjecutorAccion:
        for ejecutor in self.ejecutores:
            if ejecutor.soporta(t):
                return ejecutor
        raise SinEjecutor(f"No hay ejecutor para {t.value}")

    def ejecutar_comando(self, o: OrdenComando) -> ResultadoEjecucion:
        log.info("Orden recibida: %s %s", o.tipo.value, o.parametros)
        desenlace = None
        try:
            ejecutor = self.seleccionar_ejecutor(o.tipo)
            if o.interrumpe_uso:  # <<include>> CU08 (RF15)
                desenlace = self.notificador.mostrar_aviso(o)
            resultado = ejecutor.ejecutar(o)
        except Exception as error:
            resultado = ResultadoEjecucion(False, str(error))
        resultado = dataclasses.replace(resultado, desenlace_aviso=desenlace)
        if o.tipo is TipoAccion.INSTALAR_APP and resultado.exito:
            self.enviar_inventario()  # CU07 1b: el técnico ve la aplicación en el inventario
        try:
            self.cliente.post_resultado(o.id_comando, resultado)
        except (ErrorRed, ErrorServidor, TokenRechazado) as error:
            log.error("No se pudo informar el resultado de %s: %s", o.id_comando, error)
        return resultado
