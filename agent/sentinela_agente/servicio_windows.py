"""Servicio de Windows del agente (RNF02, decisión D3).

El servicio corre como LocalSystem y arranca automáticamente con el equipo. Una
cuenta sin privilegios de administrador no puede detenerlo ni desinstalarlo:
la lista de control de acceso por defecto de los servicios solo concede a los
usuarios autenticados consultar su estado (SERVICE_QUERY_STATUS), no detenerlo
(SERVICE_STOP), y la carpeta del agente queda restringida a SYSTEM y
Administradores. Lo instala ``instalar_servicio.ps1`` (requiere administrador).

La configuración se lee de las variables de entorno del sistema
(SENTINELA_SERVIDOR, SENTINELA_CODIGO_ENROLAMIENTO, SENTINELA_DATOS, ...).
"""
import logging
import logging.handlers
import os
import sys
import threading
from pathlib import Path

import servicemanager
import win32event
import win32service
import win32serviceutil

# pythonservice.exe carga este archivo por su ruta: se agrega la carpeta del paquete para usar imports absolutos.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sentinela_agente.agente import AgenteSentinela  # noqa: E402
from sentinela_agente.config import ConfiguracionAgente  # noqa: E402

NOMBRE_SERVICIO = "SentinelaTIAgente"
log = logging.getLogger("sentinela.agente")


def configurar_registro(carpeta: Path) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    manejador = logging.handlers.RotatingFileHandler(carpeta / "agente.log", maxBytes=1_000_000, backupCount=3,
                                                     encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[manejador], format="%(asctime)s %(levelname)s %(message)s")


class ServicioSentinela(win32serviceutil.ServiceFramework):
    _svc_name_ = NOMBRE_SERVICIO
    _svc_display_name_ = "SentinelaTI - Agente de monitoreo"
    _svc_description_ = ("Recolecta métricas, inventario y estado de las actualizaciones, y ejecuta las acciones "
                         "remotas ordenadas por el área de TI (SentinelaTI).")

    def __init__(self, args):
        super().__init__(args)
        self._evento_detener = win32event.CreateEvent(None, 0, 0, None)
        self.agente: AgenteSentinela | None = None
        self._detencion_pedida = False

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        self._detencion_pedida = True
        if self.agente:
            self.agente.detener()
        win32event.SetEvent(self._evento_detener)

    def SvcDoRun(self):
        cfg = ConfiguracionAgente(intervalo_reporte_min=int(os.getenv("SENTINELA_INTERVALO_REPORTE_MIN", "5")))
        configurar_registro(cfg.carpeta_datos)
        servicemanager.LogMsg(servicemanager.EVENTLOG_INFORMATION_TYPE, servicemanager.PYS_SERVICE_STARTED,
                              (self._svc_name_, ""))
        hilo = threading.Thread(target=self._correr_agente, args=(cfg,), daemon=True)
        hilo.start()
        win32event.WaitForSingleObject(self._evento_detener, win32event.INFINITE)
        hilo.join(timeout=30)
        if not self._detencion_pedida:
            # El agente terminó sin que nadie lo pidiera. Salir sin avisar «detenido» hace que Windows lo
            # considere una caída y lo reinicie (acciones de recuperación de instalar_servicio.ps1).
            logging.shutdown()
            os._exit(1)

    def _correr_agente(self, cfg: ConfiguracionAgente) -> None:
        """El servicio nunca debe quedar «En ejecución» con el agente muerto."""
        try:
            self.agente = AgenteSentinela(cfg)
            if not self._detencion_pedida:
                self.agente.iniciar()
        except BaseException:  # incluye SystemExit: falta el código de enrolamiento
            log.critical("El agente terminó de forma inesperada", exc_info=True)
        finally:
            win32event.SetEvent(self._evento_detener)


if __name__ == "__main__":
    win32serviceutil.HandleCommandLine(ServicioSentinela)
