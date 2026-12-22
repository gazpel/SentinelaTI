"""Opera la ventana W3 del agente desde otro proceso, como lo haría el usuario final: espera a que
aparezca, la captura (evidencia), lee sus botones por su texto y los pulsa con el mensaje estándar
BM_CLICK, sin mover el mouse real del equipo (que puede estar en uso)."""
import ctypes
import time
from pathlib import Path

import win32con
import win32gui
from PIL import ImageGrab

TITULO = "SentinelaTI — Aviso del área de TI"
ctypes.windll.shcore.SetProcessDpiAwareness(2)  # coordenadas reales de pantalla para la captura


def buscar() -> int | None:
    encontradas = []
    win32gui.EnumWindows(lambda h, _: encontradas.append(h)
                         if win32gui.GetWindowText(h) == TITULO and win32gui.IsWindowVisible(h) else None, None)
    return encontradas[0] if encontradas else None


def esperar_ventana(segundos: float = 60) -> int | None:
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        hwnd = buscar()
        if hwnd and botones(hwnd).get("Ejecutar ahora", (0, False))[1]:  # ya pasó el bloqueo inicial
            time.sleep(0.5)  # deja que termine de dibujarse
            return hwnd
        time.sleep(0.2)
    return None


def esperar_cierre(hwnd: int, segundos: float = 60) -> bool:
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        if not win32gui.IsWindow(hwnd):
            return True
        time.sleep(0.2)
    return False


def capturar(hwnd: int, archivo: Path) -> Path:
    try:
        win32gui.SetForegroundWindow(hwnd)
    except win32gui.error:
        pass  # la ventana es «siempre visible»: se captura igual
    time.sleep(0.3)
    ImageGrab.grab(bbox=win32gui.GetWindowRect(hwnd), all_screens=True).save(archivo)
    return archivo


def botones(hwnd: int) -> dict[str, tuple[int, bool]]:
    """Texto visible de cada botón → (identificador de la ventana, habilitado)."""
    encontrados = {}

    def visitar(h, _):
        if win32gui.GetClassName(h).lower() == "button":
            encontrados[win32gui.GetWindowText(h)] = (h, bool(win32gui.IsWindowEnabled(h)))
        return True

    try:
        win32gui.EnumChildWindows(hwnd, visitar, None)
    except win32gui.error:
        return {}  # la ventana se cerró mientras se recorría
    return encontrados


def ejecutar_ahora(hwnd: int) -> None:
    """Pulsa «Ejecutar ahora» y lo confirma cuando el segundo botón se habilita."""
    pulsar(hwnd, "Ejecutar ahora")
    fin = time.monotonic() + 5
    while time.monotonic() < fin:
        if botones(hwnd).get("Sí, ejecutar ahora", (0, False))[1]:
            pulsar(hwnd, "Sí, ejecutar ahora")
            return
        time.sleep(0.1)


def pulsar(hwnd: int, texto: str) -> None:
    boton = next(h for t, (h, _) in botones(hwnd).items() if t.startswith(texto))
    win32gui.PostMessage(boton, win32con.BM_CLICK, 0, 0)
