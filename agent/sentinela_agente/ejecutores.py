"""Ejecutores de acciones (L4, patrón Estrategia, decisión D12).

El agente elige el ejecutor cuyo ``soporta(tipo)`` es verdadero. Pasar una acción
de simulada a real significa cambiar un solo ejecutor.
"""
import logging
import platform
import subprocess
from abc import ABC, abstractmethod

from .modelo import OrdenComando, ResultadoEjecucion, TipoAccion

log = logging.getLogger("sentinela.agente")


class EjecutorAccion(ABC):
    simulado: bool = False

    @abstractmethod
    def soporta(self, t: TipoAccion) -> bool: ...

    @abstractmethod
    def ejecutar(self, o: OrdenComando) -> ResultadoEjecucion: ...


class EjecutorReinicioApagado(EjecutorAccion):
    """RF08. Usa ``shutdown.exe`` de Windows. Con ``acciones_reales=False`` (valor por defecto fuera
    de la VM de pruebas) solo registra lo que habría hecho: así se puede probar el flujo completo
    en el equipo de desarrollo sin apagarlo."""

    def __init__(self, acciones_reales: bool, ejecutar_proceso=subprocess.run):
        self.acciones_reales = acciones_reales
        self._ejecutar_proceso = ejecutar_proceso

    def soporta(self, t: TipoAccion) -> bool:
        return t is TipoAccion.REINICIAR_APAGAR

    def ejecutar(self, o: OrdenComando) -> ResultadoEjecucion:
        modo = o.parametros.get("modo")
        if modo not in ("Reiniciar", "Apagar"):
            return ResultadoEjecucion(False, f"Modo desconocido: {modo!r}")
        argumentos = ["shutdown", "/r" if modo == "Reiniciar" else "/s", "/t", "15",
                      "/c", "SentinelaTI: acción ordenada por el área de TI."]
        if not self.acciones_reales:
            log.warning("[modo seguro] Se habría ejecutado: %s", " ".join(argumentos))
            return ResultadoEjecucion(True, "Modo seguro: la orden no se ejecutó en el equipo real.", simulado=True)
        if platform.system() != "Windows":
            return ResultadoEjecucion(False, "El reinicio remoto solo está soportado en Windows (RNF09).")
        r = self._ejecutar_proceso(argumentos, capture_output=True, text=True)
        if r.returncode != 0:
            return ResultadoEjecucion(False, (r.stderr or r.stdout or f"código {r.returncode}").strip())
        return ResultadoEjecucion(True, None)


class EjecutorInstalacion(EjecutorAccion):
    """RF09. Instala en silencio con winget la aplicación del catálogo indicada por el servidor.
    Igual que el reinicio, solo actúa sobre el equipo con ``acciones_reales=True`` (VM de pruebas)."""

    def __init__(self, acciones_reales: bool, ejecutar_proceso=subprocess.run, segundos_maximos: int = 900):
        self.acciones_reales = acciones_reales
        self._ejecutar_proceso = ejecutar_proceso
        self.segundos_maximos = segundos_maximos

    def soporta(self, t: TipoAccion) -> bool:
        return t is TipoAccion.INSTALAR_APP

    @staticmethod
    def argumentos(identificador: str) -> list[str]:
        return ["winget", "install", "--id", identificador, "--exact", "--silent", "--scope", "machine",
                "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity"]

    def ejecutar(self, o: OrdenComando) -> ResultadoEjecucion:
        identificador = o.parametros.get("identificadorWinget", "")
        if not identificador or any(c.isspace() for c in identificador):
            return ResultadoEjecucion(False, f"Identificador de winget inválido: {identificador!r}")
        argumentos = self.argumentos(identificador)
        if not self.acciones_reales:
            log.warning("[modo seguro] Se habría ejecutado: %s", " ".join(argumentos))
            return ResultadoEjecucion(True, "Modo seguro: la aplicación no se instaló en el equipo real.",
                                      simulado=True)
        if platform.system() != "Windows":
            return ResultadoEjecucion(False, "La instalación remota solo está soportada en Windows (RNF09).")
        try:
            r = self._ejecutar_proceso(argumentos, capture_output=True, text=True, timeout=self.segundos_maximos)
        except FileNotFoundError:
            return ResultadoEjecucion(False, "winget no está disponible en el equipo (supuesto del ERS).")
        except subprocess.TimeoutExpired:
            return ResultadoEjecucion(False, f"La instalación superó {self.segundos_maximos // 60} minutos.")
        if r.returncode != 0:
            detalle = (r.stderr or r.stdout or "").strip().splitlines()
            return ResultadoEjecucion(False, f"winget terminó con código {r.returncode}"
                                             + (f": {detalle[-1]}" if detalle else ""))
        return ResultadoEjecucion(True, f"{o.parametros.get('nombre', identificador)} instalada.")


class EjecutorSimulado(EjecutorAccion):
    """RF10 (actualización del SO), RF11 (formateo) y RF12 (escritorio remoto): recorre el ciclo de vida
    sin tocar el equipo. En el escritorio remoto, el resultado exitoso significa «sesión aceptada»."""

    simulado = True
    TIPOS = (TipoAccion.FORMATEAR, TipoAccion.ACTUALIZAR_SO, TipoAccion.ESCRITORIO_REMOTO)

    def soporta(self, t: TipoAccion) -> bool:
        return t in self.TIPOS

    def ejecutar(self, o: OrdenComando) -> ResultadoEjecucion:
        log.info("[simulado] %s %s", o.tipo.value, o.parametros or "")
        if o.tipo is TipoAccion.ESCRITORIO_REMOTO:
            return ResultadoEjecucion(True, "Sesión de escritorio remoto simulada aceptada.", simulado=True)
        return ResultadoEjecucion(True, "Ejecución simulada (prototipo).", simulado=True)
