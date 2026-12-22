"""NotificadorUsuario (L4) — RF15, CU08 (wireframe W3).

Antes de una acción que interrumpe el uso del equipo, el agente avisa al usuario
final con una cuenta regresiva de 5 minutos. El usuario puede ejecutarla de
inmediato o posponerla **una sola vez** 30 minutos; pasado ese plazo el aviso
vuelve a aparecer, ya sin la opción de posponer (CU08 2a). Si no hay una sesión
de usuario abierta, el aviso se omite (CU08 1a).

La lógica del aviso (este módulo) no depende de cómo se muestra. El «cómo» es un
PresentadorAviso intercambiable (patrón Estrategia, igual que los ejecutores):

* ``PresentadorVentana``: la ventana del wireframe W3 (controles nativos de
  Windows, en un proceso propio: ventana_aviso.py), cuando el agente corre en la sesión del usuario.
* ``PresentadorMensajeWTS``: cuando el agente corre como servicio de Windows
  (sesión 0, sin escritorio), muestra el aviso en la sesión del usuario con
  ``WTSSendMessage``.
* ``PresentadorConsola``: registra el aviso y espera; para pruebas y equipos sin
  interfaz gráfica.
"""
import logging
import subprocess
import sys
import time
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from pathlib import Path

from . import sesion_windows
from .modelo import DesenlaceAviso, OrdenComando

log = logging.getLogger("sentinela.agente")

SEGUNDOS_POSPOSICION = 30 * 60  # RF15: se puede posponer una sola vez por 30 minutos

TEXTOS = {"Reiniciar": "Su equipo se reiniciará", "Apagar": "Su equipo se apagará"}
TEXTOS_TIPO = {"ActualizarSO": "Se actualizará el sistema operativo de su equipo",
               "Formatear": "Su equipo se formateará", "InstalarApp": "Se instalará una aplicación en su equipo"}


def titulo_aviso(o: OrdenComando) -> str:
    """Texto del aviso en lenguaje simple (decisión D10 del L4)."""
    return TEXTOS.get(o.parametros.get("modo", ""), TEXTOS_TIPO.get(o.tipo.value, f"El área de TI ejecutará: {o.tipo.value}"))


class PresentadorAviso(ABC):
    @abstractmethod
    def presentar(self, titulo: str, segundos: int, permitir_posponer: bool) -> DesenlaceAviso:
        """Muestra el aviso y devuelve EJECUTAR_AHORA, CUENTA_TERMINADA o POSPUESTO (el usuario pidió posponer)."""


class PresentadorConsola(PresentadorAviso):
    def __init__(self, esperar=time.sleep):
        self._esperar = esperar

    def presentar(self, titulo: str, segundos: int, permitir_posponer: bool) -> DesenlaceAviso:
        log.warning("AVISO AL USUARIO: %s en %d s. Guarde su trabajo.", titulo, segundos)
        if segundos > 0:
            self._esperar(segundos)
        return DesenlaceAviso.CUENTA_TERMINADA


class PresentadorVentana(PresentadorAviso):
    """Ventana W3: acción, área que la ordena, cuenta regresiva y los botones «Ejecutar ahora» y
    «Posponer 30 minutos». Corre en un proceso propio (ventana_aviso.py, defecto DEF-03)."""

    def __init__(self, ejecutar_proceso=subprocess.run, esperar=time.sleep):
        self._ejecutar_proceso = ejecutar_proceso
        self._esperar = esperar

    def presentar(self, titulo: str, segundos: int, permitir_posponer: bool) -> DesenlaceAviso:
        args = [sys.executable, "-m", "sentinela_agente.ventana_aviso", titulo, str(segundos)]
        if not permitir_posponer:
            args.append("--sin-posponer")
        inicio = time.monotonic()
        try:
            r = self._ejecutar_proceso(args, cwd=Path(__file__).resolve().parents[1], capture_output=True,
                                       text=True, timeout=segundos + 60)
            return DesenlaceAviso((r.stdout or "").strip().splitlines()[-1])
        except (OSError, subprocess.SubprocessError, ValueError, IndexError) as error:
            # Sin ventana no se ejecuta antes de tiempo: se respeta el resto de la cuenta regresiva.
            log.error("No se pudo mostrar la ventana del aviso (%s); se espera la cuenta regresiva.", error)
            self._esperar(max(0.0, segundos - (time.monotonic() - inicio)))
            return DesenlaceAviso.CUENTA_TERMINADA


class PresentadorMensajeWTS(PresentadorAviso):
    """Para el agente como servicio: un mensaje en la sesión activa con Sí = ejecutar ahora y
    No = posponer 30 minutos; si nadie responde, se cierra solo al terminar la cuenta regresiva.

    Es un mensaje estándar de Windows y sus botones no se pueden bloquear. Contra una respuesta
    accidental, «No» es la opción por defecto y «Sí» se confirma en un segundo mensaje. La acción solo
    se adelanta con esa confirmación: en cualquier otro caso se respeta la cuenta regresiva."""

    TITULO = "SentinelaTI — Aviso del área de TI"

    def __init__(self, enviar=sesion_windows.enviar_mensaje, esperar=time.sleep, reloj=time.monotonic):
        self._enviar = enviar
        self._esperar = esperar
        self._reloj = reloj

    def presentar(self, titulo: str, segundos: int, permitir_posponer: bool) -> DesenlaceAviso:
        hora = (datetime.now() + timedelta(seconds=segundos)).strftime("%H:%M")
        fin = self._reloj() + segundos
        opcion_no = "se pospone 30 minutos (una sola vez)" if permitir_posponer else f"se ejecuta a las {hora}"
        while (restante := fin - self._reloj()) >= 1:
            respuesta = self._enviar(
                self.TITULO, f"{titulo} a las {hora} (en {max(1, round(restante / 60))} minutos). Guarde su trabajo."
                f"\n\n¿Ejecutar ahora?\nSí: se ejecuta de inmediato.\nNo: {opcion_no}.", int(restante), preguntar=True)
            if respuesta == sesion_windows.ID_NO and permitir_posponer:
                return DesenlaceAviso.POSPUESTO
            if respuesta != sesion_windows.ID_SI or (restante := fin - self._reloj()) < 1:
                break
            respuesta = self._enviar(
                self.TITULO, f"{titulo} AHORA y se perderá el trabajo que no haya guardado.\n\n¿Confirma?\n"
                "Sí: se ejecuta de inmediato.\nNo: vuelve al aviso anterior.", int(restante), preguntar=True)
            if respuesta == sesion_windows.ID_SI:
                return DesenlaceAviso.EJECUTAR_AHORA
            if respuesta != sesion_windows.ID_NO:
                break
        # Nadie decidió, o el mensaje no se pudo mostrar: nunca se ejecuta antes de tiempo.
        self._esperar(max(0.0, fin - self._reloj()))
        return DesenlaceAviso.CUENTA_TERMINADA


def crear_presentador() -> PresentadorAviso:
    """Elige cómo mostrar el aviso según dónde corre el agente."""
    if sesion_windows.es_servicio():
        return PresentadorMensajeWTS()
    try:
        import win32gui  # noqa: F401  (solo se comprueba que exista; la ventana corre en otro proceso)
        return PresentadorVentana()
    except ImportError:
        return PresentadorConsola()


class NotificadorUsuario:
    def __init__(self, segundos_aviso: int, esperar=time.sleep, presentador: PresentadorAviso | None = None,
                 hay_sesion=lambda: True, segundos_posposicion: int = SEGUNDOS_POSPOSICION):
        self.segundos_aviso = segundos_aviso
        self.segundos_posposicion = segundos_posposicion
        self._esperar = esperar
        self.presentador = presentador or PresentadorConsola(esperar)
        self._hay_sesion = hay_sesion

    @classmethod
    def para_este_equipo(cls, segundos_aviso: int, segundos_posposicion: int = SEGUNDOS_POSPOSICION) -> "NotificadorUsuario":
        return cls(segundos_aviso, presentador=crear_presentador(), hay_sesion=sesion_windows.hay_sesion_interactiva,
                   segundos_posposicion=segundos_posposicion)

    def mostrar_aviso(self, o: OrdenComando) -> DesenlaceAviso:
        """CU08 completo: devuelve el desenlace que se informa al servidor junto con el resultado."""
        if not self._hay_sesion():  # CU08 1a
            log.info("No hay una sesión de usuario abierta: se omite el aviso.")
            return DesenlaceAviso.SIN_SESION_ABIERTA
        titulo = titulo_aviso(o)
        desenlace = self.presentador.presentar(titulo, self.segundos_aviso, permitir_posponer=True)
        if desenlace is not DesenlaceAviso.POSPUESTO:
            return desenlace
        # CU08 2a: se registra la posposición y el aviso vuelve pasado el plazo, ya sin poder posponer.
        log.info("El usuario pospuso la acción %d minutos.", self.segundos_posposicion // 60)
        self._esperar(self.segundos_posposicion)
        self.presentador.presentar(titulo, self.segundos_aviso, permitir_posponer=False)
        return DesenlaceAviso.POSPUESTO

    def mostrar_icono_bandeja(self) -> None:
        """RNF11: el ícono lo muestra el proceso de bandeja (``python -m sentinela_agente.bandeja``)."""
        log.info("SentinelaTI activo: recolecta CPU, RAM, disco, temperatura, horas encendido, inventario y "
                 "estado de las actualizaciones (RNF05, RNF11).")
