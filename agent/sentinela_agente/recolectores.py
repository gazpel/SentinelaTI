"""RecolectorMetricas, RecolectorInventario y RecolectorActualizaciones (L4) — RF02, RF03, RF04 (D4, RNF05).

Solo se leen contadores del sistema: nunca archivos, correos, navegación,
teclado ni pantalla.
"""
import platform
import socket
import subprocess
import time
from datetime import datetime, timezone

import psutil

from .modelo import AplicacionInstalada, DatosEquipo, EstadoActualizacionSO, Inventario, Lectura, UsoDisco


class RecolectorMetricas:
    def __init__(self):
        psutil.cpu_percent(interval=None)  # la primera medición de psutil siempre es 0: se descarta

    def componer_lectura(self) -> Lectura:
        return Lectura(
            marca_tiempo=datetime.now(timezone.utc),
            uso_cpu=psutil.cpu_percent(interval=1),
            uso_ram=psutil.virtual_memory().percent,
            discos=self._discos(),
            temperatura_cpu=self._temperatura(),
            horas_encendido=(time.time() - psutil.boot_time()) / 3600,
        )

    @staticmethod
    def _discos() -> list[UsoDisco]:
        discos = []
        for particion in psutil.disk_partitions(all=False):
            if "cdrom" in particion.opts or not particion.fstype:
                continue
            try:
                uso = psutil.disk_usage(particion.mountpoint)
            except OSError:  # unidad sin medio o sin permiso
                continue
            discos.append(UsoDisco(particion.device.rstrip("\\"), uso.percent))
        return discos or [UsoDisco("?", 0.0)]

    @staticmethod
    def _temperatura() -> float | None:
        """Riesgo R1 del L1: Windows no expone la temperatura de forma estándar. Se intenta la zona
        térmica ACPI por WMI; si no existe (lo usual en VMs), queda «no disponible» (RF02)."""
        lector = getattr(psutil, "sensors_temperatures", None)
        if lector:
            for sensores in (lector() or {}).values():
                if sensores:
                    return sensores[0].current
        if platform.system() == "Windows":
            salida = _powershell("(Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature "
                                 "-ErrorAction Stop | Select-Object -First 1).CurrentTemperature")
            if salida and salida.isdigit():
                return int(salida) / 10 - 273.15  # décimas de kelvin → °C
        return None


class RecolectorInventario:
    """RF03. ``leer_hardware()`` se usa al enrolarse; ``leer_inventario()`` agrega las aplicaciones
    instaladas y se envía al enrolarse, cada 24 h y después de una instalación (CU07 1b)."""

    def leer_hardware(self) -> DatosEquipo:
        return DatosEquipo(
            nombre=socket.gethostname(),
            numero_serie=self._numero_serie(),
            modelo=_powershell("(Get-CimInstance Win32_ComputerSystem).Model") or platform.machine(),
            sistema_operativo=f"{platform.system()} {platform.release()} ({platform.version()})",
            direccion_ip=self._ip_local(),
            ultimo_usuario=self._ultimo_usuario(),
        )

    @staticmethod
    def _numero_serie() -> str:
        """El número de serie identifica al equipo en el servidor (un reenrolamiento con la misma serie
        reutiliza el registro). Muchas placas y VMs traen un valor genérico de fábrica: si se usara tal
        cual, equipos distintos se fusionarían en uno solo. En ese caso se usa el UUID del sistema."""
        serie = _powershell("(Get-CimInstance Win32_BIOS).SerialNumber")
        if es_serie_valida(serie):
            return serie
        uuid = _powershell("(Get-CimInstance Win32_ComputerSystemProduct).UUID")
        if es_serie_valida(uuid):
            return f"UUID-{uuid}"
        return f"SIN-SERIE-{socket.gethostname()}"

    @staticmethod
    def _ip_local() -> str | None:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("10.255.255.255", 1))  # no envía paquetes: solo elige la interfaz de salida
                return s.getsockname()[0]
        except OSError:
            return None

    @staticmethod
    def _ultimo_usuario() -> str | None:
        usuarios = psutil.users()
        return usuarios[-1].name if usuarios else None

    # ---- RF03 (L6) -------------------------------------------------------------------
    def leer_inventario(self) -> Inventario:
        datos = self.leer_hardware()
        return Inventario(marca_tiempo=datetime.now(timezone.utc), modelo=datos.modelo,
                          sistema_operativo=datos.sistema_operativo, direccion_ip=datos.direccion_ip,
                          ultimo_usuario=datos.ultimo_usuario, aplicaciones=self.leer_aplicaciones())

    def leer_aplicaciones(self) -> list[AplicacionInstalada]:
        """Lee las mismas claves del registro que usa «Aplicaciones instaladas» de Windows
        (Uninstall de 64 y 32 bits del equipo y del usuario). Omite componentes del sistema y
        actualizaciones, que Windows tampoco muestra en esa lista."""
        if platform.system() != "Windows":
            return []
        import winreg
        vistas = []
        for raiz, ruta in _CLAVES_UNINSTALL:
            for acceso in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
                vistas.append((raiz, ruta, acceso))
        encontradas: dict[tuple, AplicacionInstalada] = {}
        for raiz, ruta, acceso in vistas:
            try:
                clave = winreg.OpenKey(raiz, ruta, 0, winreg.KEY_READ | acceso)
            except OSError:
                continue
            with clave:
                for i in range(winreg.QueryInfoKey(clave)[0]):
                    try:
                        with winreg.OpenKey(clave, winreg.EnumKey(clave, i)) as sub:
                            app = _aplicacion_de(sub)
                    except OSError:
                        continue
                    if app:
                        encontradas[(app.nombre.lower(), app.version)] = app  # 64/32 bits pueden repetirse
        return sorted(encontradas.values(), key=lambda a: a.nombre.lower())


SERIES_GENERICAS = {
    "", "0", "none", "n/a", "na", "default string", "to be filled by o.e.m.", "system serial number",
    "not specified", "not applicable", "chassis serial number", "serial number", "123456789", "0123456789",
    "00000000-0000-0000-0000-000000000000", "ffffffff-ffff-ffff-ffff-ffffffffffff",
    "03000200-0400-0500-0006-000700080009",
}


def es_serie_valida(serie: str | None) -> bool:
    return bool(serie) and serie.strip().lower() not in SERIES_GENERICAS


class RecolectorActualizaciones:
    """RF04. Consulta el Agente de Windows Update (la misma fuente que la página Windows Update):
    cantidad de actualizaciones de software pendientes y fecha de la última actualización instalada
    con éxito. Se excluyen las definiciones de Microsoft Defender, que se instalan varias veces al día
    y harían que la fecha no informe nada sobre el estado del sistema operativo."""

    SEGUNDOS_MAXIMOS = 180  # la búsqueda puede tardar; si no responde, el valor queda «no disponible»

    def leer_estado(self) -> EstadoActualizacionSO:
        return EstadoActualizacionSO(marca_tiempo=datetime.now(timezone.utc), pendientes=self._pendientes(),
                                     fecha_ultima_instalada=self._ultima_instalada())

    def _pendientes(self) -> int | None:
        salida = _powershell("(New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher()"
                             ".Search(\"IsInstalled=0 and IsHidden=0 and Type='Software'\").Updates.Count",
                             self.SEGUNDOS_MAXIMOS)
        return int(salida) if salida and salida.isdigit() else None

    def _ultima_instalada(self) -> datetime | None:
        salida = _powershell(
            "$h=(New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher();"
            "$n=$h.GetTotalHistoryCount(); if($n -eq 0){exit 0};"
            "$h.QueryHistory(0,[Math]::Min($n,200)) | Where-Object {$_.ResultCode -eq 2 -and $_.Operation -eq 1 "
            "-and $_.Title -notmatch 'KB2267602|KB4052623|KB915597'} | Sort-Object Date -Descending | "
            "Select-Object -First 1 | ForEach-Object {$_.Date.ToUniversalTime().ToString('o')}",
            self.SEGUNDOS_MAXIMOS)
        return interpretar_fecha_iso(salida)


def interpretar_fecha_iso(texto: str | None) -> datetime | None:
    """Convierte la fecha de PowerShell ('o', con 7 decimales) a datetime en UTC."""
    if not texto:
        return None
    texto = texto.strip().replace("Z", "+00:00")
    if "." in texto:  # Python acepta como máximo 6 decimales
        base, resto = texto.split(".", 1)
        decimales = "".join(ch for ch in resto if ch.isdigit())
        zona = resto[len(decimales):]
        texto = f"{base}.{decimales[:6]}{zona}"
    try:
        fecha = datetime.fromisoformat(texto)
    except ValueError:
        return None
    return fecha if fecha.tzinfo else fecha.replace(tzinfo=timezone.utc)


_CLAVES_UNINSTALL = []
if platform.system() == "Windows":
    import winreg as _winreg
    _RUTA_UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    _CLAVES_UNINSTALL = [(_winreg.HKEY_LOCAL_MACHINE, _RUTA_UNINSTALL), (_winreg.HKEY_CURRENT_USER, _RUTA_UNINSTALL)]


def _valor(clave, nombre: str):
    import winreg
    try:
        return winreg.QueryValueEx(clave, nombre)[0]
    except OSError:
        return None


def _aplicacion_de(clave) -> AplicacionInstalada | None:
    """Mismo criterio que «Aplicaciones instaladas»: con nombre visible, que no sea componente del
    sistema ni una actualización de otro producto."""
    nombre = _valor(clave, "DisplayName")
    if not isinstance(nombre, str) or not nombre.strip():
        return None
    if _valor(clave, "SystemComponent") == 1 or _valor(clave, "ParentKeyName") or _valor(clave, "ReleaseType") in (
            "Update", "Hotfix", "Security Update"):
        return None
    version, editor = _valor(clave, "DisplayVersion"), _valor(clave, "Publisher")
    return AplicacionInstalada(nombre.strip(), str(version).strip() if version else None,
                               str(editor).strip() if editor else None)


def _powershell(comando: str, segundos: int = 15) -> str | None:
    if platform.system() != "Windows":
        return None
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", comando],
                           capture_output=True, text=True, timeout=segundos)
        return r.stdout.strip() or None if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None
