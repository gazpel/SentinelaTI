"""AlmacenToken (L4, decisión D3) — RNF01, RNF02.

El token del agente se guarda cifrado con DPAPI de Windows (CryptProtectData):
solo la misma cuenta en el mismo equipo puede descifrarlo, así que copiar el
archivo a otro equipo no sirve para suplantar al agente. Cuando el agente corre
como servicio, esa cuenta es LocalSystem y la carpeta de datos queda restringida
a SYSTEM y Administradores (ver ``instalar_servicio.ps1``).

Fuera de Windows (solo desarrollo) se guarda en texto plano. Un token en texto
plano de una versión anterior (L5) se lee y se vuelve a guardar cifrado.
"""
import ctypes
import platform
from ctypes import wintypes
from pathlib import Path

ENCABEZADO = b"DPAPI1:"


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _a_blob(datos: bytes) -> tuple[_Blob, ctypes.Array]:
    buffer = ctypes.create_string_buffer(datos, len(datos))
    return _Blob(len(datos), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer


def _desde_blob(blob: _Blob) -> bytes:
    try:
        return ctypes.string_at(blob.pbData, blob.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob.pbData)


def proteger(datos: bytes) -> bytes:
    entrada, _buffer = _a_blob(datos)
    salida = _Blob()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(entrada), "SentinelaTI", None, None, None,
                                                  0x1, ctypes.byref(salida)):  # 0x1: sin interfaz
        raise OSError(ctypes.GetLastError(), "CryptProtectData falló")
    return _desde_blob(salida)


def desproteger(datos: bytes) -> bytes:
    entrada, _buffer = _a_blob(datos)
    salida = _Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(entrada), None, None, None, None,
                                                    0x1, ctypes.byref(salida)):
        raise OSError(ctypes.GetLastError(), "CryptUnprotectData falló")
    return _desde_blob(salida)


class AlmacenToken:
    def __init__(self, carpeta: Path, cifrar: bool | None = None):
        self.ruta = Path(carpeta) / "token_agente.dat"
        self._ruta_l5 = Path(carpeta) / "token_agente.txt"
        self.cifrar = platform.system() == "Windows" if cifrar is None else cifrar

    def guardar(self, t: str) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        datos = t.encode("utf-8")
        self.ruta.write_bytes(ENCABEZADO + proteger(datos) if self.cifrar else datos)
        self._ruta_l5.unlink(missing_ok=True)

    def leer(self) -> str | None:
        if not self.ruta.exists() and self._ruta_l5.exists():  # migración del formato del L5
            plano = self._ruta_l5.read_text(encoding="utf-8").strip()
            if plano:
                self.guardar(plano)
        if not self.ruta.exists():
            return None
        datos = self.ruta.read_bytes()
        if datos.startswith(ENCABEZADO):
            try:
                datos = desproteger(datos[len(ENCABEZADO):])
            except OSError:  # otra cuenta u otro equipo: el token no sirve, hay que reenrolar
                return None
        return datos.decode("utf-8").strip() or None

    def borrar(self) -> None:
        self.ruta.unlink(missing_ok=True)
        self._ruta_l5.unlink(missing_ok=True)
