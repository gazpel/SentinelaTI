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

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        if self.agente:
            self.agente.detener()
        win32event.SetEvent(self._evento_detener)

    def SvcDoRun(self):
        cfg = ConfiguracionAgente(intervalo_reporte_min=int(os.getenv("SENTINELA_INTERVALO_REPORTE_MIN", "5")))
        configurar_registro(cfg.carpeta_datos)
        servicemanager.LogMsg(servicemanager.EVENTLOG_INFORMATION_TYPE, servicemanager.PYS_SERVICE_STARTED,
                              (self._svc_name_, ""))
        self.agente = AgenteSentinela(cfg)
        hilo = threading.Thread(target=self.agente.iniciar, daemon=True)
        hilo.start()
        win32event.WaitForSingleObject(self._evento_detener, win32event.INFINITE)
        hilo.join(timeout=30)


if __name__ == "__main__":
    win32serviceutil.HandleCommandLine(ServicioSentinela)
