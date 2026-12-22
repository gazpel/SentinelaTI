"""Consultas a los Servicios de Escritorio Remoto de Windows (WTS) con ctypes, sin dependencias.

Sirven para CU08: saber si hay un usuario con la sesión abierta (1a) y, cuando el
agente corre como servicio en la sesión 0, mostrar el aviso en la sesión del usuario.
"""
import ctypes
import platform

ES_WINDOWS = platform.system() == "Windows"
SIN_SESION = 0xFFFFFFFF
WTS_USER_NAME = 5
ID_ACEPTAR, ID_SI, ID_NO, ID_TIEMPO_AGOTADO = 1, 6, 7, 32000
MB_OK, MB_YESNO, MB_ICONWARNING, MB_SETFOREGROUND, MB_TOPMOST = 0x0, 0x4, 0x30, 0x10000, 0x40000
MB_DEFBUTTON2 = 0x100  # «No» como opción por defecto: Enter o Espacio no aceptan la acción


def sesion_activa() -> int | None:
    """Id de la sesión de la consola física, o None si nadie inició sesión."""
    if not ES_WINDOWS:
        return None
    sid = ctypes.windll.kernel32.WTSGetActiveConsoleSessionId()
    return None if sid == SIN_SESION else sid


def usuario_de_sesion(sid: int) -> str | None:
    if not ES_WINDOWS:
        return None
    buffer, largo = ctypes.c_wchar_p(), ctypes.c_uint32()
    wtsapi = ctypes.windll.wtsapi32
    if not wtsapi.WTSQuerySessionInformationW(None, sid, WTS_USER_NAME, ctypes.byref(buffer), ctypes.byref(largo)):
        return None
    try:
        return buffer.value or None
    finally:
        wtsapi.WTSFreeMemory(buffer)


def hay_sesion_interactiva() -> bool:
    sid = sesion_activa()
    return sid is not None and usuario_de_sesion(sid) is not None


def es_servicio() -> bool:
    """Los servicios de Windows corren en la sesión 0, que no tiene escritorio visible."""
    if not ES_WINDOWS:
        return False
    sid = ctypes.c_uint32()
    ok = ctypes.windll.kernel32.ProcessIdToSessionId(ctypes.windll.kernel32.GetCurrentProcessId(), ctypes.byref(sid))
    return bool(ok) and sid.value == 0


def enviar_mensaje(titulo: str, texto: str, segundos: int, preguntar: bool) -> int | None:
    """Muestra un mensaje en la sesión activa y espera la respuesta o el fin del plazo (WTSSendMessageW)."""
    sid = sesion_activa()
    if sid is None:
        return None
    respuesta = ctypes.c_uint32()
    estilo = (MB_YESNO | MB_DEFBUTTON2 if preguntar else MB_OK) | MB_ICONWARNING | MB_SETFOREGROUND | MB_TOPMOST
    ok = ctypes.windll.wtsapi32.WTSSendMessageW(
        None, sid, titulo, len(titulo) * 2, texto, len(texto) * 2, estilo, max(1, segundos),
        ctypes.byref(respuesta), True)
    return respuesta.value if ok else None
