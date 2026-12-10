"""Ícono permanente en la bandeja del sistema (RNF11).

El trabajador debe saber que su equipo está monitoreado: el ícono queda visible
mientras haya una sesión abierta y su menú abre la descripción de los datos que
se recolectan. Como un servicio de Windows no tiene escritorio, el ícono es un
proceso aparte que se inicia al iniciar sesión cada usuario:

    pythonw -m sentinela_agente.bandeja

En el modo de desarrollo (``python -m sentinela_agente``) el agente lo inicia en
el mismo proceso.
"""
import webbrowser
from pathlib import Path

DESCRIPCION = Path(__file__).parent / "recursos" / "datos_recolectados.html"
TEXTO_ICONO = "SentinelaTI: este equipo está monitoreado por el área de TI"


def imagen_icono(tamano: int = 64):
    """Escudo con el color del proyecto (#1F6F78), dibujado para no depender de un archivo de imagen."""
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (tamano, tamano), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    m = tamano // 8
    d.polygon([(m, m), (tamano - m, m), (tamano - m, tamano // 2), (tamano // 2, tamano - m), (m, tamano // 2)],
              fill=(31, 111, 120, 255))
    d.line([(tamano * 0.32, tamano * 0.47), (tamano * 0.45, tamano * 0.6), (tamano * 0.7, tamano * 0.33)],
           fill="white", width=max(2, tamano // 11))
    return img


def abrir_descripcion() -> bool:
    return webbrowser.open(DESCRIPCION.as_uri())


def crear_icono(servidor: str | None = None):
    import pystray

    estado = f"Conectado a {servidor}" if servidor else "Agente instalado"
    menu = pystray.Menu(
        pystray.MenuItem(TEXTO_ICONO, None, enabled=False),
        pystray.MenuItem(estado, None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("¿Qué datos se recolectan?", lambda: abrir_descripcion(), default=True),
    )
    return pystray.Icon("SentinelaTI", imagen_icono(), TEXTO_ICONO[:63], menu)


def iniciar_icono(servidor: str | None = None):
    """Muestra el ícono sin bloquear (lo usa el modo de desarrollo). Devuelve el ícono o None si no se pudo."""
    try:
        icono = crear_icono(servidor)
        icono.run_detached()
        return icono
    except Exception:  # sin escritorio o sin las dependencias: el agente sigue funcionando
        return None


if __name__ == "__main__":
    crear_icono().run()
