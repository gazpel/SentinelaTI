"""Ventana del aviso al usuario final (wireframe W3, RF15) en un proceso propio.

Corre en un proceso aparte que escribe el desenlace en su salida estándar:

    python -m sentinela_agente.ventana_aviso "Su equipo se reiniciará" 300 [--sin-posponer]

Por qué un proceso aparte: el agente ejecuta cada orden en su propio hilo y una interfaz gráfica
creada en un hilo secundario de un proceso de larga vida terminaba cerrando el agente (defecto
DEF-03). Por qué controles nativos de Windows: tienen texto accesible (lectores de pantalla,
herramientas de automatización) y responden a los mensajes estándar, de modo que la prueba de
sistema opera la ventana igual que un usuario sin mover el mouse real (defecto DEF-04).

Si la ventana falla, el agente no se detiene: el presentador espera la cuenta regresiva.
"""
import argparse
import ctypes
import time
from datetime import datetime, timedelta

from .modelo import DesenlaceAviso

TITULO_VENTANA = "SentinelaTI — Aviso del área de TI"
TEXTO_EJECUTAR = "Ejecutar ahora"
TEXTO_POSPONER = "Posponer 30 minutos"
TEXTO_YA_POSPUESTO = "Ya se pospuso una vez"
_ID_EJECUTAR, _ID_POSPONER, _TEMPORIZADOR = 1001, 1002, 1


def _rgb(r: int, g: int, b: int) -> int:
    return r | (g << 8) | (b << 16)


def mostrar(titulo: str, segundos: int, permitir_posponer: bool) -> DesenlaceAviso:
    import win32api
    import win32con
    import win32gui

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        pass
    escala = ctypes.windll.user32.GetDpiForSystem() / 96 if hasattr(ctypes.windll.user32, "GetDpiForSystem") else 1
    px = lambda v: int(round(v * escala))  # noqa: E731

    resultado = {"d": DesenlaceAviso.CUENTA_TERMINADA}
    fin = time.monotonic() + segundos
    hora = (datetime.now() + timedelta(seconds=segundos)).strftime("%H:%M")
    blanco = win32gui.CreateSolidBrush(_rgb(255, 255, 255))
    controles: dict[str, int] = {}

    def fuente(alto: int, peso: int = 400):
        lf = win32gui.LOGFONT()
        lf.lfHeight, lf.lfWeight, lf.lfFaceName = -px(alto), peso, "Segoe UI"
        return win32gui.CreateFontIndirect(lf)

    def reloj_texto() -> str:
        restante = max(0, int(round(fin - time.monotonic())))
        return f"{restante // 60:02d}:{restante % 60:02d}"

    def procedimiento(hwnd, msg, wparam, lparam):
        if msg == win32con.WM_TIMER:
            texto = reloj_texto()
            win32gui.SetWindowText(controles["reloj"], texto)
            if texto == "00:00":
                win32gui.DestroyWindow(hwnd)
            return 0
        if msg == win32con.WM_COMMAND and win32api.HIWORD(wparam) == win32con.BN_CLICKED:
            ident = win32api.LOWORD(wparam)
            if ident == _ID_EJECUTAR:
                resultado["d"] = DesenlaceAviso.EJECUTAR_AHORA
            elif ident == _ID_POSPONER and permitir_posponer:
                resultado["d"] = DesenlaceAviso.POSPUESTO
            else:
                return 0
            win32gui.DestroyWindow(hwnd)
            return 0
        if msg == win32con.WM_CTLCOLORSTATIC:
            color = {controles.get("encabezado"): _rgb(0x1F, 0x6F, 0x78),
                     controles.get("reloj"): _rgb(0xB0, 0x2A, 0x2A)}.get(lparam, _rgb(0x20, 0x20, 0x20))
            win32gui.SetTextColor(wparam, color)
            win32gui.SetBkColor(wparam, _rgb(255, 255, 255))
            return blanco
        if msg == win32con.WM_CLOSE:
            return 0  # no se puede cerrar sin decidir
        if msg == win32con.WM_DESTROY:
            ctypes.windll.user32.KillTimer(hwnd, _TEMPORIZADOR)
            win32gui.PostQuitMessage(0)
            return 0
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    clase = win32gui.WNDCLASS()
    clase.lpszClassName = "SentinelaTIAviso"
    clase.lpfnWndProc = procedimiento
    clase.hInstance = win32api.GetModuleHandle(None)
    clase.hbrBackground = blanco
    clase.hCursor = win32gui.LoadCursor(0, win32con.IDC_ARROW)
    win32gui.RegisterClass(clase)

    ancho, alto = px(470), px(305)
    x = (win32api.GetSystemMetrics(win32con.SM_CXSCREEN) - ancho) // 2
    y = (win32api.GetSystemMetrics(win32con.SM_CYSCREEN) - alto) // 2
    ventana = win32gui.CreateWindowEx(
        win32con.WS_EX_TOPMOST | win32con.WS_EX_DLGMODALFRAME, clase.lpszClassName, TITULO_VENTANA,
        win32con.WS_CAPTION | win32con.WS_POPUP | win32con.WS_VISIBLE, x, y, ancho, alto, 0, 0, clase.hInstance, None)

    def control(clave, tipo, texto, estilo, izq, arriba, w, h, letra, ident=0):
        hwnd = win32gui.CreateWindow(tipo, texto, win32con.WS_CHILD | win32con.WS_VISIBLE | estilo,
                                     px(izq), px(arriba), px(w), px(h), ventana, ident, clase.hInstance, None)
        win32gui.SendMessage(hwnd, win32con.WM_SETFONT, letra, True)
        controles[clave] = hwnd
        return hwnd

    normal, grande, reloj = fuente(10), fuente(15, 600), fuente(30, 600)
    control("encabezado", "STATIC", "Aviso del área de TI", 0, 24, 16, 420, 20, normal)
    control("titulo", "STATIC", titulo, 0, 24, 38, 420, 30, grande)
    control("reloj", "STATIC", reloj_texto(), win32con.SS_CENTER, 24, 72, 420, 50, reloj)
    control("mensaje", "STATIC", f"La acción se ejecutará a las {hora}. Guarde su trabajo y cierre los "
            "documentos abiertos.", 0, 24, 126, 420, 40, normal)
    control("ejecutar", "BUTTON", TEXTO_EJECUTAR, win32con.BS_PUSHBUTTON | win32con.WS_TABSTOP,
            24, 186, 150, 32, normal, _ID_EJECUTAR)
    posponer = control("posponer", "BUTTON", TEXTO_POSPONER if permitir_posponer else TEXTO_YA_POSPUESTO,
                       win32con.BS_PUSHBUTTON | win32con.WS_TABSTOP, 254, 186, 190, 32, normal, _ID_POSPONER)
    if not permitir_posponer:
        win32gui.EnableWindow(posponer, False)

    ctypes.windll.user32.SetTimer(ventana, _TEMPORIZADOR, 250, None)
    try:
        win32gui.SetForegroundWindow(ventana)  # el aviso debe captar la atención
    except win32gui.error:
        pass  # Windows puede negar el foco; la ventana igual queda «siempre visible»
    win32gui.PumpMessages()
    win32gui.UnregisterClass(clase.lpszClassName, clase.hInstance)
    return resultado["d"]


def main() -> None:
    p = argparse.ArgumentParser(description="Ventana W3 del aviso al usuario final")
    p.add_argument("titulo")
    p.add_argument("segundos", type=int)
    p.add_argument("--sin-posponer", action="store_true")
    a = p.parse_args()
    print(mostrar(a.titulo, a.segundos, not a.sin_posponer).value, flush=True)


if __name__ == "__main__":
    main()
