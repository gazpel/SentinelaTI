"""Dibuja el consumo del agente medido en ST-09 (RNF03) a partir de la evidencia JSON, con Pillow.

Uso: python sistema/grafico_rnf03.py  →  docs/L6/img/rnf03_consumo.png
"""
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

RAIZ = Path(__file__).resolve().parents[1]
EVIDENCIA = RAIZ / "docs" / "L6" / "evidencia" / "st09_rnf03_consumo_agente.json"
SALIDA = RAIZ / "docs" / "L6" / "img" / "rnf03_consumo.png"

ESCALA = 2  # se dibuja al doble y se reduce: líneas suaves
ANCHO, ALTO = 900, 485  # a 15,9 cm de ancho, 14 px ≈ 7 pt: el texto impreso queda legible
TINTA, SECUNDARIO, GRILLA = (29, 43, 45), (91, 107, 110), (226, 232, 233)
SERIE, LIMITE = (31, 111, 120), (176, 42, 42)


def fuente(tam, negrita=False):
    nombre = "segoeuib.ttf" if negrita else "segoeui.ttf"
    try:
        return ImageFont.truetype(nombre, tam * ESCALA)
    except OSError:
        return ImageFont.load_default()


def panel(d, caja, xs, ys, y_max, limite, titulo, unidad, promedio):
    x0, y0, x1, y1 = [v * ESCALA for v in caja]
    d.text((x0, y0 - 50 * ESCALA), titulo, font=fuente(16, True), fill=TINTA)
    d.text((x0, y0 - 26 * ESCALA), f"Promedio {promedio} · límite RNF03 {limite:g} {unidad}".replace(".", ","), font=fuente(14), fill=SECUNDARIO)
    for i in range(6):
        v = y_max * i / 5
        y = y1 - (y1 - y0) * i / 5
        d.line([(x0, y), (x1, y)], fill=GRILLA, width=ESCALA)
        etiqueta = f"{v:g}".replace(".", ",")
        d.text((x0 - 10 * ESCALA, y), etiqueta, font=fuente(14), fill=SECUNDARIO, anchor="rm")
    for minuto in range(0, 61, 10):
        x = x0 + (x1 - x0) * minuto / 60
        d.text((x, y1 + 10 * ESCALA), f"{minuto}", font=fuente(14), fill=SECUNDARIO, anchor="mt")
    d.text(((x0 + x1) / 2, y1 + 30 * ESCALA), "minutos de operación", font=fuente(14), fill=SECUNDARIO, anchor="mt")
    yl = y1 - (y1 - y0) * min(limite, y_max) / y_max
    for x in range(int(x0), int(x1), 10 * ESCALA):  # límite punteado
        d.line([(x, yl), (min(x + 5 * ESCALA, x1), yl)], fill=LIMITE, width=2 * ESCALA)
    d.text((x1, yl - 6 * ESCALA), f"límite {limite:g} {unidad}".replace(".", ","), font=fuente(14, True), fill=LIMITE, anchor="rb")
    puntos = [(x0 + (x1 - x0) * x / 60, y1 - (y1 - y0) * min(y, y_max) / y_max) for x, y in zip(xs, ys)]
    d.line(puntos, fill=SERIE, width=2 * ESCALA, joint="curve")


def main():
    datos = json.loads(EVIDENCIA.read_text(encoding="utf-8"))
    serie = datos["serie"]
    t0 = serie[0][0]
    xs = [(t - t0) / 60 for t, _, _ in serie]
    cpu = [c for _, c, _ in serie]
    ram = [r for _, _, r in serie]
    img = Image.new("RGB", (ANCHO * ESCALA, ALTO * ESCALA), "white")
    d = ImageDraw.Draw(img)
    panel(d, (52, 84, 425, 380), xs, cpu, 2.5, 2.0, "CPU del agente (% del equipo)", "%",
          f"{datos['cpu_promedio_pct']} %")
    panel(d, (515, 84, 885, 380), xs, ram, 150, 100, "RAM del agente (MB)", "MB", f"{datos['ram_promedio_mb']} MB")
    d.text((10 * ESCALA, 450 * ESCALA),
           f"ST-09: {datos['muestras']} muestras cada 2 s durante {datos['minutos']:g} min; "
           "incluye los procesos hijos (PowerShell del ciclo diario).", font=fuente(14), fill=SECUNDARIO)
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    img.resize((ANCHO, ALTO), Image.LANCZOS).save(SALIDA)
    print(SALIDA)


if __name__ == "__main__":
    main()
