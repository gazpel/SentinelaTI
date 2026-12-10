"""Genera la documentación técnica final del L6 (plan de pruebas, evidencia y documento integrador).

Uso: python docs/L6/generar_documento_l6.py <raíz del repo>

Toma el estilo del documento del L4, los requerimientos de la ERS (L2) y los casos del L5 directamente de sus
documentos, y los resultados de las pruebas de la evidencia en docs/L6/evidencia (JUnit y JSON). Así las
tablas del documento no se copian a mano: si se vuelven a ejecutar las pruebas, el documento se regenera.
"""
import copy
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

import docx
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

REPO = Path(sys.argv[1])
DOCS = REPO / "docs"
L2 = DOCS / "L2/L2 - SentinelaTI - ERS.docx"
L4 = DOCS / "L4/L4 - SentinelaTI - Arquitectura, diseño OO y wireframe.docx"
L5 = DOCS / "L5/L5 - SentinelaTI - Prototipo y esbozo del plan de pruebas.docx"
SALIDA = DOCS / "L6/L6 - SentinelaTI - Plan de pruebas y documentación técnica final.docx"
EVID = DOCS / "L6/evidencia"
UML = DOCS / "uml"

# ============================================================================ estilo (el del L4)
d = docx.Document(str(L4))
cuerpo = d.element.body
sect_final = copy.deepcopy(cuerpo[-1])
for el in list(cuerpo):
    cuerpo.remove(el)
cuerpo.append(sect_final)
sec = d.sections[-1]
sec.orientation = WD_ORIENT.PORTRAIT
sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
MARCA = RGBColor(0x1F, 0x6F, 0x78)
n_tabla = n_figura = 0


def runs(p, texto, tam=None):
    """Texto con **negrita** y `código` como runs reales."""
    for trozo in re.split(r"(\*\*[^*]+\*\*|`[^`]+`)", texto):
        if not trozo:
            continue
        if trozo.startswith("**"):
            r = p.add_run(trozo[2:-2]); r.bold = True
        elif trozo.startswith("`"):
            r = p.add_run(trozo[1:-1]); r.font.name = "Consolas"; r.font.size = Pt(tam - 0.5 if tam and tam < 10 else 9)
            r._element.rPr.rFonts.set(qn("w:eastAsia"), "Consolas")
        else:
            r = p.add_run(trozo)
        if tam and not trozo.startswith("`"):
            r.font.size = Pt(tam)
    return p


def par(texto="", alineado=None, tam=None, negrita=False):
    p = d.add_paragraph()
    if negrita:
        r = p.add_run(texto); r.bold = True
        if tam: r.font.size = Pt(tam)
    else:
        runs(p, texto, tam)
    if alineado is not None: p.alignment = alineado
    return p


def h(nivel, texto):
    return d.add_heading(texto, level=nivel)


def vinetas(items):
    for it in items:
        runs(d.add_paragraph(style="List Bullet"), it)


def numeros(items):
    numeracion = d.part.numbering_part.element
    num_id_estilo = d.styles["List Number"].element.pPr.numPr.numId.val
    nuevo = numeracion.add_num(numeracion.num_having_numId(num_id_estilo).abstractNumId.val)
    ov = OxmlElement("w:lvlOverride"); ov.set(qn("w:ilvl"), "0")
    ini = OxmlElement("w:startOverride"); ini.set(qn("w:val"), "1"); ov.append(ini); nuevo.append(ov)
    for it in items:
        p = d.add_paragraph(style="List Number")
        numPr = p._p.get_or_add_pPr().get_or_add_numPr()
        numPr.get_or_add_ilvl().val = 0
        numPr.get_or_add_numId().val = nuevo.numId
        runs(p, it)


def sombrear(celda, color="EAF4F5"):
    shd = OxmlElement("w:shd"); shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), color)
    celda._tc.get_or_add_tcPr().append(shd)


COLOR_RESULTADO = {"Aprobado": "E3F2E1", "Aprobada": "E3F2E1", "Cumple": "E3F2E1", "Implementado": "E3F2E1",
                   "Parcial": "FFF1CC", "Simulado": "FFF1CC", "No ejecutada": "F2F2F2", "Fallida": "F6E3E3",
                   "Crítica": "F6E3E3", "Alta": "FFF1CC", "Media": "EAF4F5", "Baja": "F2F2F2"}


def tabla(titulo, encabezados, filas, anchos=None, tam=8.5, colorear=()):
    """colorear: índices de columna cuyo valor se sombrea según COLOR_RESULTADO."""
    global n_tabla
    n_tabla += 1
    cap = d.add_paragraph(); cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = cap.add_run(f"Tabla {n_tabla}. {titulo}"); r.bold = True; r.font.size = Pt(9)
    cap.paragraph_format.keep_with_next = True
    t = d.add_table(rows=1, cols=len(encabezados)); t.style = "Table Grid"; t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for i, e in enumerate(encabezados):
        c = t.rows[0].cells[i]; c.text = ""; sombrear(c)
        rr = c.paragraphs[0].add_run(e); rr.bold = True; rr.font.size = Pt(tam)
    trPr = t.rows[0]._tr.get_or_add_trPr(); th = OxmlElement("w:tblHeader"); th.set(qn("w:val"), "true"); trPr.append(th)
    for fila in filas:
        celdas = t.add_row().cells
        for i, valor in enumerate(fila):
            celdas[i].text = ""
            celdas[i].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.LEFT
            runs(celdas[i].paragraphs[0], str(valor), tam)
            if i in colorear:
                clave = str(valor).split(" ")[0].split("(")[0].strip()
                if clave in COLOR_RESULTADO:
                    sombrear(celdas[i], COLOR_RESULTADO[clave])
    if anchos:
        for i, a in enumerate(anchos):
            t.columns[i].width = Cm(a)
        for fila in t.rows:
            for i, a in enumerate(anchos):
                fila.cells[i].width = Cm(a)
    d.add_paragraph().paragraph_format.space_after = Pt(2)
    return n_tabla


def figura(ruta: Path, titulo, ancho=None):
    """Sin ancho, la imagen ocupa el máximo que cabe en la página (15,9 × 23,2 cm): así la letra de los diagramas queda ≥ 7 pt."""
    global n_figura
    n_figura += 1
    if not ruta.exists():
        if os.environ.get("BORRADOR") != "1":
            raise FileNotFoundError(ruta)
        par(f"[falta la imagen {ruta.name}]", WD_ALIGN_PARAGRAPH.CENTER)
        cap = d.add_paragraph(); cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap.add_run(f"Figura {n_figura}. {titulo}").italic = True
        return n_figura
    p = d.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    if ancho is None:
        from PIL import Image
        w, h_px = Image.open(ruta).size
        ancho = min(15.9, 23.2 * w / h_px)
    p.add_run().add_picture(str(ruta), width=Cm(ancho))
    cap = d.add_paragraph(); cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = cap.add_run(f"Figura {n_figura}. {titulo}"); r.italic = True; r.font.size = Pt(9)
    return n_figura


def salto():
    d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def indice():
    p = d.add_paragraph()
    for tipo, texto in (("begin", None), (None, 'TOC \\o "1-3" \\h \\z \\u'), ("separate", None), (None, None), ("end", None)):
        r = p.add_run()
        if tipo:
            fc = OxmlElement("w:fldChar"); fc.set(qn("w:fldCharType"), tipo); r._r.append(fc)
        elif texto:
            it = OxmlElement("w:instrText"); it.set(qn("xml:space"), "preserve"); it.text = texto; r._r.append(it)
        else:
            r.text = "Actualice el índice (clic derecho › Actualizar campos)."


def num(x, dec=1):
    return f"{x:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


# ============================================================================ datos de entrada
ers = docx.Document(str(L2))
RF = {r.cells[0].text.strip(): {"texto": r.cells[1].text.strip(), "actor": r.cells[2].text.strip(),
                                "prioridad": r.cells[3].text.strip(), "criterio": r.cells[4].text.strip()}
      for r in ers.tables[6].rows[1:]}
RNF = {r.cells[0].text.strip(): {"categoria": r.cells[2].text.strip(), "texto": r.cells[3].text.strip(),
                                 "verificacion": r.cells[4].text.strip()} for r in ers.tables[7].rows[1:]}
cab = [c.text.replace("\n", "").strip() for c in ers.tables[21].rows[0].cells]
RF_CU = {r.cells[0].text.strip(): [cab[i] for i, c in enumerate(r.cells) if c.text.strip() == "X"]
         for r in ers.tables[21].rows[1:] if r.cells[0].text.strip().startswith("RF")}
RNF_CU = {r.cells[0].text.strip(): r.cells[2].text.strip() for r in ers.tables[22].rows[1:]}
assert len(RF) == 18 and len(RNF) == 12, (len(RF), len(RNF))

l5 = docx.Document(str(L5))
CASOS_L5 = [(r.cells[0].text.strip(), r.cells[1].text.strip(), r.cells[2].text.strip(), r.cells[4].text.strip())
            for r in l5.tables[12].rows[1:]]
assert len(CASOS_L5) == 33

# resultados JUnit: caso → [aprobadas, total]
RESULTADO = defaultdict(lambda: [0, 0])
ARCHIVO_CASO = {}
for xml in sorted(EVID.glob("junit_*.xml")):
    for tc in ET.parse(xml).getroot().iter("testcase"):
        m = re.match(r"test_(cp|it)(\d+)", tc.get("name", ""))
        if not m:
            continue
        caso = f"{m.group(1).upper()}-{int(m.group(2)):02d}"
        ok = not any(x.tag in ("failure", "error", "skipped") for x in tc)
        RESULTADO[caso][0] += ok; RESULTADO[caso][1] += 1
        ARCHIVO_CASO.setdefault(caso, xml.stem.replace("junit_", "") + "/" + tc.get("classname", "").replace(".", "/") + ".py")
RESUMEN = json.loads((EVID / "resumen_pruebas_automatizadas.json").read_text(encoding="utf-8"))
TOTAL_AUTOMATIZADAS = sum(s["total"] for s in RESUMEN["suites"])
APROBADAS_AUTOMATIZADAS = sum(s["aprobadas"] for s in RESUMEN["suites"])

SISTEMA = []
for archivo in sorted(EVID.glob("st*.json")):
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    if "resultados" in datos:
        SISTEMA += [{**r, "fecha": datos["fecha"]} for r in datos["resultados"]]
    else:  # ST-09 (RNF03) guarda la medición directamente
        SISTEMA.append({"id": "ST-09", "requisitos": "RNF03", "fecha": datos["fecha"], "aprobada": datos["aprobada"],
                        "descripcion": "El agente consume en promedio ≤ 2 % de CPU y ≤ 100 MB de RAM durante 1 hora",
                        "obtenido": f"CPU promedio {num(datos['cpu_promedio_pct'], 3)} % (máximo {num(datos['cpu_maximo_pct'], 2)} %); "
                                    f"RAM promedio {num(datos['ram_promedio_mb'])} MB (máximo {num(datos['ram_maximo_mb'])} MB "
                                    f"durante el ciclo diario); {datos['muestras']} muestras en {datos['minutos']:g} min",
                        "observacion": "Incluye los procesos hijos del agente. Medición con psutil (equivalente al Monitor de rendimiento)."})


def limpiar(texto: str) -> str:
    """Resultados legibles: fechas ISO sin microsegundos, listas y diccionarios de Python sin su sintaxis."""
    texto = re.sub(r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})(\.\d+)?(Z|\+00:00)", r"\1 \2 UTC", texto)
    texto = re.sub(r"(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})\+00:00", r"\1 \2 UTC", texto)
    texto = texto.replace("True", "sí").replace("False", "no")
    texto = re.sub(r"[\[\]{}']", "", texto)
    return texto


for r in SISTEMA:
    r["obtenido"] = limpiar(str(r["obtenido"]))
SISTEMA.sort(key=lambda r: (int(re.search(r"\d+", r["id"]).group()), r["id"]))
ST_MEDIO = json.loads((EVID / "st09_rnf03_consumo_agente.json").read_text(encoding="utf-8"))

# ============================================================================ catálogo de casos
# Casos nuevos del L6 (los CP-01 a CP-33 vienen del L5). Nivel: U = unitaria, U* = unitaria sobre el
# equipo Windows real (integración con el sistema operativo).
CASOS_L6 = [
    ("CP-34", "RF03, RF06", "El inventario se registra y aparece en el detalle del equipo.", "U"),
    ("CP-35", "RF03", "Un inventario nuevo reemplaza al vigente; uno más antiguo se ignora (DEF-02).", "U"),
    ("CP-36", "RF03, RNF01, RNF05", "Validación del inventario: 0, 2.000 y 2.001 aplicaciones, marca futura y petición sin token.", "U"),
    ("CP-37", "RF04", "El estado de las actualizaciones se registra y se reemplaza (DEF-02).", "U"),
    ("CP-38", "RF04, RNF05", "Particiones de la cantidad de pendientes, fechas futuras y campos no definidos en la ERS.", "U"),
    ("CP-39", "RF09, RF14", "Instalación de una aplicación del catálogo: ciclo de la orden y entrada de bitácora.", "U"),
    ("CP-40", "RF09", "Una aplicación fuera del catálogo o inactiva no se puede ordenar (422).", "U"),
    ("CP-41", "RF09, RF03", "La aplicación instalada aparece en el inventario; una instalación fallida registra el motivo.", "U"),
    ("CP-42", "RF10, RF15", "La actualización del SO simulada recorre Pendiente → Entregado → Ejecutado con aviso.", "U"),
    ("CP-43", "RF12, RF14", "El escritorio remoto simulado registra el inicio y el fin de la sesión.", "U"),
    ("CP-44", "RF12", "Terminar una sesión fuera de su estado se rechaza; una sesión no terminada expira.", "U"),
    ("CP-45", "RF15, RF14", "El desenlace del aviso queda registrado; un desenlace desconocido se rechaza.", "U"),
    ("CP-46", "RF17, RNF07", "Las acciones nuevas exigen sesión y el permiso del rol.", "U"),
    ("CP-47", "RF15", "Aviso de 5 minutos, «Ejecutar ahora», posposición única de 30 minutos, sin sesión abierta y texto simple.", "U"),
    ("CP-48", "RF09, RF03", "Instalación silenciosa con winget, modo seguro, fallos informados, identificador inválido y reenvío del inventario.", "U"),
    ("CP-49", "RF03, RF04", "El ciclo diario envía inventario y actualizaciones, se reintenta sin conexión y no detiene al agente.", "U"),
    ("CP-50", "RF01, RF03", "Datos reales del equipo y aplicaciones iguales a las de Windows (oráculo PowerShell independiente; DEF-01).", "U*"),
    ("CP-51", "RF04", "Interpretación de la fecha de Windows Update; «no disponible» no se informa como cero.", "U"),
    ("CP-52", "RNF02, RNF01", "Token cifrado con DPAPI, migración del token del L5, token corrupto y sesión interactiva detectada.", "U*"),
    ("CP-53", "RF10, RF12", "El ejecutor simulado no modifica el equipo.", "U"),
    ("CP-54", "RF15", "La ventana del aviso corre en otro proceso; si falla se respeta la cuenta regresiva (DEF-03).", "U*"),
    ("CP-55", "RF15", "Los botones del aviso tienen texto accesible y se operan con mensajes estándar (DEF-04).", "U*"),
    ("CP-56", "RNF01", "Sin token válido, la API responde 401 antes de validar el cuerpo (DEF-05).", "U"),
    ("CP-57", "RNF11, RNF05", "El ícono de bandeja queda visible con su menú y la descripción lista solo los datos de RF02–RF04.", "U*"),
]
CASOS_IT = [
    ("IT-01", "RF01, RF02, RF05", "Enrolamiento y lectura del equipo real aparecen en el parque."),
    ("IT-02", "RF08, RF15, RF14", "Reinicio de punta a punta con posposición y entrada de bitácora cerrada."),
    ("IT-03", "RNF04, RF02", "Corte de red: la cola local entrega todas las lecturas en orden y sin duplicados."),
    ("IT-04", "RF09, RF03", "Instalación desde el catálogo y aplicación visible en el inventario."),
    ("IT-05", "RF10", "Actualización del SO simulada de punta a punta."),
    ("IT-06", "RF12", "Sesión de escritorio remoto simulada: aceptada por el agente y terminada por el técnico."),
    ("IT-07", "RF03", "El inventario real del equipo llega completo al servidor."),
    ("IT-08", "RF01", "Con el token revocado, el agente se vuelve a enrolar solo."),
]

# ============================================================================ riesgo y prioridad
NIVEL = {"Alto": 3, "Medio": 2, "Bajo": 1, "Alta": 3, "Media": 2, "Baja": 1}
RIESGO = {
    "RF01": ("Alto", "Media", "Puerta de entrada de cada equipo; lee hardware real."),
    "RF02": ("Alto", "Media", "Sin lecturas no hay monitoreo; depende del equipo y de la red."),
    "RF03": ("Medio", "Alta", "Nuevo en el L6; lee el registro de Windows."),
    "RF04": ("Medio", "Alta", "Nuevo en el L6; usa la API COM de Windows Update."),
    "RF05": ("Medio", "Baja", "Probado desde el L5; solo consulta."),
    "RF06": ("Medio", "Baja", "Probado desde el L5; solo consulta."),
    "RF07": ("Medio", "Baja", "Validaciones simples ya cubiertas en el L5."),
    "RF08": ("Alto", "Media", "Interrumpe el trabajo del usuario y no se puede deshacer."),
    "RF09": ("Medio", "Alta", "Nuevo; ejecuta un instalador en el equipo (winget)."),
    "RF10": ("Bajo", "Media", "Simulado por alcance; comparte el flujo de las órdenes."),
    "RF11": ("Alto", "Baja", "Destructivo, aunque simulado y con doble confirmación."),
    "RF12": ("Bajo", "Media", "Simulado; ciclo de vida propio (sesión abierta)."),
    "RF13": ("Medio", "Baja", "CRUD probado desde el L5."),
    "RF14": ("Alto", "Baja", "Es la evidencia de auditoría de toda acción."),
    "RF15": ("Alto", "Alta", "Interfaz en el equipo del usuario, hilos y procesos; nuevo en el L6."),
    "RF16": ("Medio", "Media", "Reglas con valores límite y estados."),
    "RF17": ("Alto", "Baja", "Control de acceso al panel; probado desde el L5."),
    "RF18": ("Bajo", "Baja", "Consulta con filtros."),
    "RNF01": ("Alto", "Media", "Confidencialidad de todo el tráfico y autenticación."),
    "RNF02": ("Alto", "Media", "Que el usuario no pueda detener el agente ni leer su token."),
    "RNF03": ("Medio", "Media", "El agente no debe entorpecer al usuario."),
    "RNF04": ("Alto", "Media", "Pérdida o duplicación de lecturas ante cortes."),
    "RNF05": ("Alto", "Baja", "Privacidad del trabajador (Ley 19.628 y 21.719)."),
    "RNF06": ("Medio", "Baja", "Usabilidad del listado de críticos."),
    "RNF07": ("Alto", "Baja", "Funciones exclusivas del Administrador."),
    "RNF08": ("Medio", "Baja", "Tiempo de respuesta con 200 equipos."),
    "RNF09": ("Medio", "Media", "Compatibilidad entre versiones de Windows y navegadores."),
    "RNF10": ("Bajo", "Baja", "Restricción de tecnología y proceso."),
    "RNF11": ("Medio", "Baja", "Deber de informar al trabajador (art. 154 bis)."),
    "RNF12": ("Alto", "Baja", "Inmutabilidad de la auditoría."),
}


def prioridad_de(req: str) -> str:
    impacto, prob, _ = RIESGO[req]
    v = NIVEL[impacto] * NIVEL[prob]
    return "Crítica" if v >= 6 else "Alta" if v >= 3 else "Media" if v == 2 else "Baja"


ORDEN_PRIORIDAD = {"Crítica": 0, "Alta": 1, "Media": 2, "Baja": 3}


def requisitos_de(texto: str) -> list[str]:
    return re.findall(r"RN?F\d{2}", texto)


def prioridad_caso(reqs: str) -> str:
    ps = [prioridad_de(r) for r in requisitos_de(reqs) if r in RIESGO]
    return min(ps, key=ORDEN_PRIORIDAD.get) if ps else "Media"


def resultado_caso(caso: str) -> str:
    ok, total = RESULTADO.get(caso, (0, 0))
    if total == 0:
        return "No ejecutada"
    return f"Aprobado ({ok}/{total})" if ok == total else f"Fallida ({ok}/{total})"


CATALOGO = [(i, req, obj, "U", None) for i, req, obj, _ in CASOS_L5] + [(i, req, obj, niv, None) for i, req, obj, niv in CASOS_L6]
CASOS_POR_REQ = defaultdict(list)
for i, req, *_ in CATALOGO:
    for r in requisitos_de(req):
        CASOS_POR_REQ[r].append(i)
for i, req, _ in CASOS_IT:
    for r in requisitos_de(req):
        CASOS_POR_REQ[r].append(i)
for st in SISTEMA:
    for r in requisitos_de(st["requisitos"]):
        if st["id"] not in CASOS_POR_REQ[r]:
            CASOS_POR_REQ[r].append(st["id"])

DEFECTOS = [
    ["DEF-01", "Crítica", "Sistema (recolector real; las unitarias usaban dobles)", "Agente · `recolectores.py`",
     "El agente no se podía enrolar en un equipo real: `AttributeError` en `leer_hardware()`.",
     "Dos métodos quedaron indentados dentro de `es_serie_valida()` en un cambio anterior.",
     "Se devolvieron a `RecolectorInventario` y se agregaron pruebas sobre el equipo real.", "CP-50, ST-01a",
     "CP-50 y ST-01a aprobadas"],
    ["DEF-02", "Alta", "Unitaria (CP-35, CP-37)", "Servidor · `dominio/monitoreo.py`",
     "Reenviar el inventario o el estado del SO respondía 500 (`IntegrityError UNIQUE`).",
     "Reemplazar la composición 0..1 insertaba el registro nuevo antes de borrar el anterior.",
     "`actualizar_inventario()` y `actualizar_estado_so()` actualizan en sitio e ignoran reportes más antiguos.",
     "CP-35, CP-37", "CP-35 y CP-37: fallidas → aprobadas; backend completo aprobado"],
    ["DEF-03", "Alta", "Sistema (ST-02)", "Agente · `notificador.py`",
     "Al mostrar el aviso W3, el agente terminaba con «Tcl_AsyncDelete» (código 3).",
     "La ventana se creaba en el hilo de cada orden, dentro de un proceso de larga vida.",
     "La ventana corre en un proceso propio (`ventana_aviso.py`); si falla, se respeta la cuenta regresiva.",
     "CP-54, ST-02, ST-03", "CP-54 aprobada; ST-02a, ST-02b y ST-03 aprobadas"],
    ["DEF-04", "Media", "Sistema (automatización de ST-02 y ST-03)", "Agente · `ventana_aviso.py`",
     "Los botones del aviso no exponían su texto ni respondían a los mensajes estándar de Windows; la prueba fallaba de forma intermitente (1–2 de 12).",
     "La biblioteca gráfica dibujaba los botones sin texto accesible y solo reaccionaba al mouse real.",
     "La ventana se rehízo con controles nativos de Windows (texto accesible, BM_CLICK, deshabilitado real).",
     "CP-55, ST-02a", "CP-55 aprobada; ST-01 a ST-08: 12/12"],
    ["DEF-05", "Media", "Sistema (ST-12e, RNF01)", "Servidor · `presentacion/dependencias.py`",
     "Una petición del agente sin token y con cuerpo inválido recibía 422 (con el formato esperado) en vez de 401.",
     "El token se validaba en el servicio, después de que el framework validara el cuerpo.",
     "La dependencia `token_agente` autentica al equipo antes de leer el cuerpo.",
     "CP-56, ST-12e", "CP-56: 12 de 15 fallidas antes → 15/15; ST-12e aprobada"],
    ["DEF-06", "Baja", "Sistema (revisión del panel)", "Panel · `vistas/EscritorioRemoto.jsx`",
     "El mensaje de sesión terminada mostraba un punto doble («a. m.. Quedó»).",
     "La fecha formateada ya termina en punto.", "Se reescribió la frase.", "Revisión visual",
     "Verificado en el navegador"],
]

# ============================================================================ portada
for _ in range(2): par()
for texto, tam in (("Universidad de Santiago de Chile", 13), ("Departamento de Ingeniería Informática", 12),
                   ("Fundamentos de Ingeniería de Software", 12)):
    par(texto, WD_ALIGN_PARAGRAPH.CENTER, tam)
for _ in range(4): par()
par("Laboratorio 6", WD_ALIGN_PARAGRAPH.CENTER, 14)
par("Plan de pruebas y documentación técnica final", WD_ALIGN_PARAGRAPH.CENTER, 18, negrita=True)
p = par("SentinelaTI", WD_ALIGN_PARAGRAPH.CENTER, 28, negrita=True); p.runs[0].font.color.rgb = MARCA
par("Plataforma de monitoreo y mantención remota de computadores para equipos de TI", WD_ALIGN_PARAGRAPH.CENTER, 12)
par("Sistema v1.0  ·  Documento versión 1.0", WD_ALIGN_PARAGRAPH.CENTER, 10)
for _ in range(7): par()
for t in ("Integrantes: Felipe Cifuentes, Paula Rivas", "Profesor: Joaquín Macías Cáceres",
          "Repositorio: https://github.com/gazpel/SentinelaTI (rama feat/l6, que se integra a main por pull request)",
          "Fecha: 10 de diciembre de 2026"):
    par(t, negrita=True)
salto()

par("Historial de versiones", tam=16, negrita=True)
tabla("Historial de versiones del documento.", ["Versión", "Fecha", "Autor(es)", "Descripción"], [
    ["1.0", "10-12-2026", "F. Cifuentes, P. Rivas",
     "Documentación técnica final: integra el L1 a L5 en un hilo de trazabilidad, agrega el plan de pruebas completo "
     "(unitarias, integración y sistema, priorizado por riesgo), la evidencia de su ejecución, el registro de defectos con "
     "su ciclo de corrección y la matriz de trazabilidad de punta a punta."]], [1.6, 2.2, 3.2, 9.0])
par("Índice", tam=16, negrita=True)
indice()
salto()

# ============================================================================ 1. Introducción
h(1, "1. Introducción")
h(2, "1.1 Propósito y lectores")
par("Este documento es la documentación técnica final de SentinelaTI. Reúne en un solo hilo lo que el proyecto produjo "
    "durante el semestre: el problema que resuelve, los requerimientos que lo especifican, los modelos y el diseño que los "
    "satisfacen, el código que los implementa y las pruebas que demuestran que funcionan. Está pensado para un lector que no "
    "participó en el proyecto (un evaluador, un cliente o el equipo que lo mantenga): con este documento y el repositorio debe "
    "poder entender qué hace el sistema, por qué está construido así y con qué evidencia se afirma que cumple.")
h(2, "1.2 Cómo leer este documento: el hilo de trazabilidad")
par("Cada sección retoma un eslabón de la cadena y cita los identificadores del eslabón anterior, de modo que cualquier "
    "afirmación se puede seguir en ambas direcciones. La sección 8 cierra el hilo con la matriz completa.")
tabla("El hilo de trazabilidad y dónde se desarrolla cada eslabón.", ["Eslabón", "Identificadores", "Origen", "Sección"], [
    ["Problema, objetivos y alcance", "O1–O4, alcance real/simulado", "L1", "2"],
    ["Requerimientos", "RF01–RF18, RNF01–RNF12", "L2 (ERS v1.0)", "3"],
    ["Casos de uso y modelo de clases", "CU01–CU11, clases del dominio", "L3, refinado en L4 y L6", "4"],
    ["Arquitectura y decisiones de diseño", "D1–D12, ajustes AJ1–AJ15", "L4, ajustado en L5 y L6", "4"],
    ["Implementación", "Archivos y endpoints", "L5 y L6", "5"],
    ["Plan de pruebas", "CP-01–CP-57, IT-01–IT-08, ST-01–ST-13", "L5 (esbozo) y L6", "6"],
    ["Evidencia y defectos", "Resultados, DEF-01–DEF-06", "L6", "7"],
    ["Matriz de punta a punta", "RF/RNF → CU → diseño → código → pruebas → resultado", "L6", "8"],
], [4.2, 5.2, 3.6, 2.0])
h(2, "1.3 Resumen del estado final")
n_st = len(SISTEMA); n_st_ok = sum(r["aprobada"] for r in SISTEMA)
vinetas([
    f"**Requerimientos funcionales:** los 18 RF están implementados; RF10, RF11 y RF12 simulan su efecto sobre el equipo, como fijó el alcance del L1 y la propia ERS.",
    f"**Pruebas automatizadas:** {APROBADAS_AUTOMATIZADAS} de {TOTAL_AUTOMATIZADAS} aprobadas (unitarias del servidor y del agente, e integración agente ↔ API).",
    f"**Pruebas de sistema:** {n_st_ok} de {n_st} verificaciones aprobadas, con la API y el agente reales corriendo en un equipo con Windows 11.",
    "**Defectos:** se encontraron 6 (1 crítico, 2 altos, 2 medios y 1 bajo); los 6 se corrigieron y su re-ejecución está aprobada.",
    "**Requerimientos no funcionales:** 8 de 12 se verificaron completos; RNF02, RNF06, RNF09 y RNF10 quedan verificados en parte, porque su criterio exige una VM con cuenta estándar, usuarios reales, varias versiones de Windows y navegadores, o PostgreSQL (sección 9).",
])
h(2, "1.4 Convenciones")
vinetas([
    "El diseño usa camelCase (`registrarOrden()`); el código Python usa snake_case (`registrar_orden()`), por PEP 8. La correspondencia es directa.",
    "Las rutas son relativas a la raíz del repositorio. Las pruebas se citan por su identificador (CP, IT, ST); el nombre de la función de prueba empieza con ese identificador (`test_cp47_...`).",
    "**Modo seguro:** el agente registra un reinicio, un apagado o una instalación sin aplicarlos al equipo, salvo que la variable `SENTINELA_ACCIONES_REALES=1` lo autorice. Todas las pruebas sobre el equipo de desarrollo usan este modo.",
    "En los diagramas, el estereotipo «modificada» marca lo que cambió respecto del L4 y «nueva» lo que se agregó.",
])

# ============================================================================ 2. Problema y contexto (L1)
h(1, "2. Problema, contexto y alcance")
h(2, "2.1 Problema")
par("En una empresa mediana, el área de TI administra decenas o cientos de computadores en distintas áreas y en teletrabajo. "
    "La mantención es reactiva: TI se entera de un disco lleno, un equipo sobrecalentado o un sistema sin parches cuando el usuario "
    "levanta un ticket. Revisar un equipo exige ir al puesto, lo que consume horas del técnico e interrumpe al trabajador. No hay "
    "una vista centralizada del parque, ni un historial que permita anticiparse a las fallas, ni una forma de reiniciar, actualizar "
    "o instalar software sin intervenir presencialmente.")
h(2, "2.2 Objetivos")
tabla("Objetivos del proyecto (L1) y requerimientos que los concretan.", ["ID", "Objetivo", "Requerimientos"], [
    ["O1", "Recolectar automáticamente, con un agente en cada equipo, información de estado, hardware y software.", "RF01–RF04, RNF03–RNF05"],
    ["O2", "Presentar el estado actual e histórico en un panel web, con alertas ante valores críticos.", "RF05–RF07, RF16, RNF06, RNF08"],
    ["O3", "Enviar comandos remotos con permisos por rol y registro de auditoría.", "RF08–RF15, RF17, RF18, RNF07, RNF12"],
    ["O4", "Impedir que el usuario final desinstale o detenga el agente, informándole que el equipo está monitoreado.", "RNF02, RNF11"],
], [1.2, 10.0, 4.8])
h(2, "2.3 Solución")
par("SentinelaTI tiene tres piezas. El **agente** es un servicio de Windows que recolecta métricas, inventario y estado de las "
    "actualizaciones, los envía al servidor y consulta si hay órdenes para ejecutar. El **servidor** (API REST) almacena los datos, "
    "calcula el estado de cada equipo, genera alertas, administra las órdenes, los usuarios y la bitácora. El **panel web** es la "
    "interfaz de los técnicos y administradores de TI.")
h(2, "2.4 Actores y partes interesadas")
tabla("Actores del sistema (L1, L2).", ["Actor", "Tipo", "Interés y forma de uso"], [
    ["Técnico de TI", "Principal", "Revisa el parque, atiende alertas y ordena acciones de mantención."],
    ["Administrador de TI", "Principal", "Todo lo del técnico, más umbrales, usuarios y formateo."],
    ["Agente SentinelaTI", "Sistema", "Reporta el estado del equipo y ejecuta las órdenes."],
    ["Usuario final (trabajador)", "Secundario", "Recibe los avisos antes de una acción y sabe que su equipo está monitoreado (RNF11)."],
    ["Organización / dirección", "Interesado", "Menos tiempo de soporte presencial, inventario confiable y cumplimiento legal."],
], [3.6, 2.2, 10.2])
h(2, "2.5 Alcance")
tabla("Alcance final del sistema.", ["Categoría", "Contenido"], [
    ["Implementado con efecto real", "Enrolamiento, lecturas cada 5 minutos con cola local, inventario y estado de Windows Update cada 24 h, "
     "panel con listado, detalle, historial y alertas, umbrales, usuarios con roles, reinicio/apagado, instalación desde el catálogo "
     "aprobado (winget), aviso al usuario con posposición, bitácora con filtros, servicio de Windows e ícono de bandeja."],
    ["Implementado con efecto simulado", "Actualización del SO (RF10), formateo (RF11) y escritorio remoto (RF12): siguen el flujo completo "
     "de orden, aviso y bitácora, pero el agente no modifica el equipo. Así lo fijan el L1 y la ERS."],
    ["Fuera del alcance", "macOS y Linux, aplicación móvil, integración con directorios corporativos y transmisión real de la pantalla."],
], [4.4, 11.6])
par("Las acciones remotas con efecto real se prueban en modo seguro en el equipo de desarrollo, y su ejecución real queda para "
    "una máquina virtual (sección 9): el proyecto nunca reinicia ni instala software en un equipo personal.")
h(2, "2.6 Proceso y recorrido de los laboratorios")
par("El proyecto siguió Scrum adaptado al curso: cada laboratorio fue un sprint cuyo incremento es el documento técnico y, desde el "
    "L5, el código funcional. Cada cambio entra a la rama principal por pull request revisado por la otra integrante (RNF10).")
tabla("Qué aportó cada laboratorio al sistema final.", ["Lab", "Entregable", "Aporte que se integra en este documento"], [
    ["L1", "Definición y planificación", "Problema, objetivos, alcance real/simulado, stack, proceso y riesgos (sección 2)."],
    ["L2", "ERS v1.0", "RF01–RF18 y RNF01–RNF12 con su criterio de aceptación, y la matriz RF → CU (sección 3)."],
    ["L3", "Modelado UML", "Casos de uso, dominio y secuencias de CU02 y CU07 (sección 4)."],
    ["L4", "Arquitectura, diseño OO y wireframes", "Capas, componentes, despliegue, decisiones D1–D12, clases refinadas y W1–W3 (sección 4)."],
    ["L5", "Prototipo y esbozo del plan de pruebas", "12 RF implementados, ajustes AJ1–AJ10 y casos CP-01–CP-33 (secciones 5 y 6)."],
    ["L6", "Plan de pruebas y documentación final", "Los 6 RF restantes, RNF02 y RNF11, pruebas de integración y de sistema, defectos y trazabilidad (secciones 5–8)."],
], [1.2, 4.6, 10.2])

# ============================================================================ 3. Requerimientos (L2)
h(1, "3. Requerimientos")
par("La ERS v1.0 (L2) es la referencia de esta sección: el texto de cada requerimiento y su criterio de aceptación se leen "
    "directamente de ese documento. La columna «Estado final» resume la sección 8, donde cada uno se enlaza con su diseño, su código "
    "y sus pruebas.")
h(2, "3.1 Requerimientos funcionales")
SIMULADOS = {"RF10", "RF11", "RF12"}
filas = []
for rf, v in RF.items():
    corto = v["texto"].replace("El sistema deberá ", "").replace("El agente deberá ", "")
    corto = corto[0].upper() + corto[1:]
    corto = corto if len(corto) < 150 else corto[:147].rsplit(" ", 1)[0] + "…"
    filas.append([rf, corto, v["prioridad"], ", ".join(RF_CU.get(rf, [])),
                  "Simulado (por alcance)" if rf in SIMULADOS else "Implementado"])
T_RF = tabla("Requerimientos funcionales (ERS v1.0), casos de uso y estado final.", ["RF", "Requerimiento (resumen)", "Prioridad", "CU", "Estado final"],
      filas, [1.2, 8.6, 1.6, 2.0, 2.6], colorear=(4,))
h(2, "3.2 Requerimientos no funcionales")
ESTADO_RNF = {"RNF01": "Cumple", "RNF02": "Parcial", "RNF03": "Cumple", "RNF04": "Cumple", "RNF05": "Cumple", "RNF06": "Parcial",
              "RNF07": "Cumple", "RNF08": "Cumple", "RNF09": "Parcial", "RNF10": "Parcial", "RNF11": "Cumple", "RNF12": "Cumple"}
tabla("Requerimientos no funcionales (ERS v1.0), criterio de verificación y estado final.",
      ["RNF", "Requerimiento (resumen)", "Criterio de la ERS", "Estado final"],
      [[k, v["texto"][:160] + ("…" if len(v["texto"]) > 160 else ""), v["verificacion"], ESTADO_RNF[k]] for k, v in RNF.items()],
      [1.3, 6.6, 6.0, 2.1], tam=8, colorear=(3,))
h(2, "3.3 Casos de uso")
par("Los 11 casos de uso del L2 se modelaron en el L3 (Figura 1 de la sección 4). Todo RF se realiza en al menos un caso de uso: "
    f"la columna «CU» de la Tabla {T_RF} es la matriz RF → CU de la ERS, y se repite en la matriz de punta a punta (sección 8).")

# ============================================================================ 4. Modelo y diseño
h(1, "4. Modelo, arquitectura y diseño")
h(2, "4.1 Casos de uso")
F_CU = figura(UML / "casos_de_uso_l6.png", "Diagrama de casos de uso (L3), en disposición vertical.")
h(2, "4.2 Arquitectura lógica")
par("El servidor sigue una arquitectura en cuatro capas (presentación, aplicación, dominio e infraestructura) y el agente es un "
    "componente separado que solo habla con el servidor por HTTPS y siempre inicia la comunicación (D2). Las dependencias "
    "apuntan hacia el dominio: los servicios de aplicación usan contratos de repositorio definidos en el dominio, y la "
    "infraestructura los implementa con SQLAlchemy (patrón Repositorio).")
figura(UML / "arquitectura_componentes.png", "Vista de componentes (L4).")
h(2, "4.3 Arquitectura física")
F_DESP = figura(UML / "arquitectura_despliegue_l6.png", "Vista de despliegue final (L6): el agente como servicio, el aviso y el ícono en la sesión del usuario.")
h(2, "4.4 Decisiones de diseño y su verificación")
par("El L4 justificó doce decisiones de diseño por los RNF que atienden y definió cómo se verificaría cada una. La última columna "
    "indica con qué prueba de este laboratorio se verificó.")
tabla("Decisiones de diseño del L4 y su verificación en el L6.", ["Decisión", "RNF", "Verificación en el L6", "Resultado"], [
    ["D1 Servidor único con HTTPS y token por agente", "RNF01", "ST-12a–e, CP-56, CP-31", "Aprobado"],
    ["D2 El agente siempre inicia la comunicación", "RNF01, RNF02", "ST-02 a ST-06: toda orden llega por el sondeo del agente, que no escucha conexiones entrantes", "Aprobado"],
    ["D3 Servicio de Windows con token protegido", "RNF02", "CP-52 (DPAPI); servicio instalable (`instalar_servicio.ps1`). Cuenta estándar: pendiente de VM", "Parcial"],
    ["D4 Recolectores acotados", "RNF03, RNF05", "ST-09 (1 h), CP-14, CP-38, CP-57", "Aprobado"],
    ["D5 Cola local con reenvío ordenado", "RNF04", "CP-30, IT-03, ST-10", "Aprobado"],
    ["D6 Estado precalculado y listado paginado", "RNF06, RNF08", "ST-11, ST-11b (200 equipos)", "Aprobado"],
    ["D7 Autorización por permiso en un servicio", "RNF07", "CP-07, CP-26, CP-46, ST-07", "Aprobado"],
    ["D8 Código de Windows solo en el agente", "RNF09", "Revisión de dependencias; panel probado en Chromium. Otras versiones: pendiente", "Parcial"],
    ["D9 Tres piezas desplegables", "RNF10", "Repositorio y READMEs; PostgreSQL por variable de entorno", "Parcial"],
    ["D10 Ícono de bandeja y aviso en lenguaje simple", "RNF11", "CP-47e, CP-57, ST-02a (captura del aviso)", "Aprobado"],
    ["D11 Bitácora antes de la orden e inmutable", "RNF12", "CP-27, ST-08", "Aprobado"],
    ["D12 Contrato de red sin comportamiento y ejecutores intercambiables", "RNF09, RNF10", "CP-33, CP-48, CP-53: pasar de simulado a real cambió solo el ejecutor de instalación", "Aprobado"],
], [5.0, 2.0, 7.0, 2.0], colorear=(3,))
h(2, "4.5 Modelo de clases final")
par("Los diagramas siguientes reemplazan a los del L4 y reflejan el código entregado; se generaron a partir de él y se revisaron "
    "con un script que compara clases, atributos y operaciones con el código (sección 7.6). El dominio se presenta en cuatro partes y el agente en dos.")
F_USU = figura(UML / "clases_dominio_l6_usuarios.png", "Dominio final (1/4): seguridad, usuarios y auditoría.")
F_ENU = figura(UML / "clases_dominio_l6_enumeraciones.png", "Dominio final (2/4): enumeraciones.")
F_MON = figura(UML / "clases_dominio_l6_monitoreo.png", "Dominio final (3/4): monitoreo del parque, con el inventario y el estado de las actualizaciones.")
par("En el monitoreo, cada lectura es única por equipo y marca de tiempo (AJ8), «superar» un umbral es ser estrictamente "
    "mayor (AJ9) y el inventario y el estado del SO se actualizan en sitio, ignorando un reporte más antiguo que el vigente (AJ14).")
F_ACC = figura(UML / "clases_dominio_l6_acciones.png", "Dominio final (4/4): acciones remotas, catálogo de aplicaciones y aviso al usuario.")
par("Las cinco subclases de Comando comparten una tabla (herencia de tabla única). La actualización del SO (RF10) y el escritorio "
    "remoto (RF12) son simulados; una sesión remota aceptada deja el comando Entregado hasta que el técnico la termina (AJ15).")
F_APL = figura(UML / "clases_aplicacion_l6.png", "Servicios de aplicación finales y las dependencias entre ellos.")
T_DEP = tabla("Contratos de repositorio que usa cada servicio de aplicación (dependencias del diagrama anterior hacia la persistencia).",
      ["Servicio", "Repositorios"], [
    ["ParqueComputacional", "EquipoRepository, LecturaRepository, AlertaRepository"],
    ["ServicioAcciones", "ComandoRepository, EquipoRepository, CatalogoRepository"],
    ["ServicioRecepcionDatos", "EquipoRepository, LecturaRepository, ConfiguracionRepository"],
    ["ServicioAutenticacion · ServicioUsuarios", "UsuarioRepository"],
    ["ServicioConfiguracion · GestorAlertas", "ConfiguracionRepository (y AlertaRepository en GestorAlertas)"],
    ["ServicioEnrolamiento · ServicioDisponibilidad", "EquipoRepository"],
    ["BitacoraAuditoria", "BitacoraRepository"],
], [6.0, 10.0])
F_PER = figura(UML / "clases_persistencia_l6.png", "Contratos de persistencia (dominio) e implementaciones SQL (infraestructura).")
F_AGE = figura(UML / "clases_agente_l6.png", "Agente final (1/2): recolección y comunicación.")
F_AGE2 = figura(UML / "clases_agente_l6_ordenes.png", "Agente final (2/2): órdenes remotas y aviso al usuario (patrón Estrategia en ejecutores y presentadores).")
h(2, "4.6 Comportamiento: secuencias")
par("Las secuencias de CU07 del L4 (orden y ejecución) siguen vigentes y se verifican de punta a punta con IT-02 y ST-02. El L6 agrega "
    "la secuencia de CU08, que modela el aviso con posposición única de RF15 y su ejecución en un proceso propio (ajuste AJ11).")
figura(UML / "secuencia_cu07_l4_orden.png", "CU07, parte 1: la orden, su autorización y su registro previo en la bitácora (L4).")
figura(UML / "secuencia_cu07_l4_ejecucion.png", "CU07, parte 2: entrega y ejecución en el equipo (L4).")
F_CU08 = figura(UML / "secuencia_cu08_l6_aviso.png", "CU08 (L6): aviso al usuario con cuenta regresiva y posposición única.")
h(2, "4.7 Patrones de diseño")
tabla("Patrones aplicados y dónde se ven.", ["Patrón", "Dónde", "Qué resuelve"], [
    ["Arquitectura en capas", "Servidor (`presentacion`, `aplicacion`, `dominio`, `infraestructura`)", "Separa HTTP, casos de uso, reglas e implementación de la persistencia."],
    ["Repositorio", "`dominio/repositorios.py` ↔ `infraestructura/repositorios_sql.py`", "El dominio no conoce la base de datos; SQLite y PostgreSQL usan el mismo código."],
    ["Estrategia", "`EjecutorAccion` y `PresentadorAviso` en el agente", "Cambiar de simulado a real, o de ventana a mensaje de servicio, sin tocar el agente."],
    ["Herencia de tabla única", "`Comando` y sus cinco subclases", "Cada tipo de orden con su regla (`interrumpeUso()`) en una sola tabla."],
    ["Objeto de transferencia", "`OrdenComando`, `ResultadoEjecucion`, esquemas Pydantic", "El contrato de red no lleva comportamiento (D12)."],
    ["Unidad de trabajo por petición", "`dependencias.py` (una transacción por petición)", "Bitácora y orden se confirman juntas o ninguna (D11)."],
], [3.6, 6.2, 6.2])
h(2, "4.8 Ajustes al diseño")
par("Los ajustes AJ1–AJ10 surgieron al implementar el L5; AJ11–AJ15, al implementar y probar el L6. Todos están reflejados en los "
    "diagramas de la sección 4.5.")
tabla("Ajustes al diseño del L4 y su reflejo en los diagramas finales.", ["ID", "Ajuste", "Motivo", "Figura"], [
    ["AJ1", "Entidades con el mapeo declarativo de SQLAlchemy.", "Evita dos modelos paralelos.", f"Fig. {F_USU}–{F_ACC}"],
    ["AJ2", "*RepositoryPg → *RepositorySql.", "Misma implementación para PostgreSQL y SQLite.", f"Fig. {F_PER}"],
    ["AJ3", "SQLite en desarrollo y pruebas.", "Cambia solo `SENTINELA_BD_URL`.", f"Fig. {F_DESP}"],
    ["AJ4", "ParqueComputacional como servicio de consulta.", "Hay un solo parque.", f"Fig. {F_APL}"],
    ["AJ5", "Valor `Denegado` en EstadoComando.", "Registrar intentos sin permiso.", f"Fig. {F_ENU}"],
    ["AJ6", "La sesión vive en el JWT, no en la base.", "Validar la firma evita una consulta por petición.", f"Fig. {F_USU}"],
    ["AJ7", "La bitácora copia nombres y no tiene clave foránea al comando.", "Legible aunque cambien los datos (RNF12, D11).", f"Fig. {F_USU}"],
    ["AJ8", "Lectura única por (equipo, marca de tiempo).", "Sin duplicados al reenviar (RNF04).", f"Fig. {F_MON}"],
    ["AJ9", "«Superar» el umbral es estrictamente mayor.", "Lectura literal de RF16 (CP-21).", f"Fig. {F_MON}"],
    ["AJ10", "Operaciones de repositorio adicionales.", "Las necesitan los servicios.", f"Fig. {F_PER}, Tabla {T_DEP}"],
    ["AJ11", "El aviso W3 corre en un proceso propio con controles nativos.", "DEF-03 y DEF-04.", f"Fig. {F_AGE2} y {F_CU08}"],
    ["AJ12", "PresentadorAviso (Estrategia): ventana, mensaje de servicio o consola.", "El servicio corre en la sesión 0, sin escritorio.", f"Fig. {F_AGE2}"],
    ["AJ13", "El token del agente se valida en la capa de presentación antes del cuerpo.", "DEF-05 (RNF01).", "—"],
    ["AJ14", "Inventario y estado del SO se actualizan en sitio.", "DEF-02.", f"Fig. {F_MON}"],
    ["AJ15", "Una sesión remota deja el comando Entregado hasta que el técnico la termina.", "RF12 registra inicio y fin.", f"Fig. {F_ACC}"],
], [1.2, 6.4, 5.6, 2.8])

# ============================================================================ 5. Implementación
h(1, "5. Implementación")
h(2, "5.1 Estructura del repositorio")
tabla("Carpetas del repositorio y componente al que corresponden.", ["Carpeta", "Contenido", "Componente"], [
    ["`backend/app/presentacion`", "Routers FastAPI, esquemas y dependencias", "API REST (capa de presentación)"],
    ["`backend/app/aplicacion`", "Servicios de los casos de uso", "Capa de aplicación"],
    ["`backend/app/dominio`", "Entidades, reglas, enumeraciones y contratos de repositorio", "Capa de dominio"],
    ["`backend/app/infraestructura`", "Repositorios SQL, base de datos, seguridad", "Capa de infraestructura"],
    ["`backend/tests`", "Pruebas unitarias y por capas del servidor", "Pruebas (CP)"],
    ["`agent/sentinela_agente`", "Agente: recolectores, cola, cliente, ejecutores, aviso, servicio, bandeja", "Agente"],
    ["`agent/tests`", "Pruebas del agente (incluye las que leen el equipo real)", "Pruebas (CP)"],
    ["`frontend/src`", "Panel React: vistas, componentes y cliente de la API", "Panel web"],
    ["`integracion`", "Pruebas agente ↔ API", "Pruebas (IT)"],
    ["`sistema`", "Pruebas de sistema con procesos reales y scripts de evidencia", "Pruebas (ST)"],
    ["`docs`", "Documentos L1–L6, diagramas UML, wireframes y evidencia", "Documentación"],
], [4.4, 7.4, 4.2])
h(2, "5.2 Tecnologías")
tabla("Tecnologías y versiones.", ["Pieza", "Tecnología", "Motivo"], [
    ["Agente", f"Python {RESUMEN['python']}, psutil, pywin32, pystray, winget", "Lenguaje del equipo; acceso a Windows (DPAPI, WTS, servicio)."],
    ["API", "FastAPI, Uvicorn, SQLAlchemy 2, PyJWT", "Contrato OpenAPI automático y validación con tipos."],
    ["Base de datos", "PostgreSQL (producción); SQLite (desarrollo y pruebas)", "El mismo código funciona con ambas (AJ3)."],
    ["Panel", "React 19, React Router, Recharts, Vite", "Componentes reutilizables y gráficos de historial."],
    ["Pruebas", "pytest, httpx, junit XML; PowerShell como oráculo independiente", "Un solo lenguaje de pruebas; resultados legibles por el generador de este documento."],
], [2.6, 6.4, 7.0])
h(2, "5.3 Lo que agregó el L6")
tabla("Funcionalidad implementada en el L6.", ["Requerimiento", "Implementación", "Dónde"], [
    ["RF03 Inventario", "Lectura del registro de Windows (64 y 32 bits, máquina y usuario) sin componentes del sistema ni parches; envío al enrolarse, cada 24 h y tras instalar.", "`recolectores.py`, `servicio_recepcion_datos.py`"],
    ["RF04 Actualizaciones", "Pendientes con la API de Windows Update y fecha de la última instalada (sin definiciones de antivirus).", "`RecolectorActualizaciones`"],
    ["RF09 Instalar aplicación", "Catálogo aprobado (8 aplicaciones) y `winget install --silent` en el agente.", "`CatalogoAplicaciones`, `EjecutorInstalacion`"],
    ["RF10 Actualizar SO", "Orden simulada con aviso al usuario.", "`ComandoActualizacionSO`, `EjecutorSimulado`"],
    ["RF12 Escritorio remoto", "Sesión simulada: el agente la acepta y el técnico la termina; inicio y fin en la bitácora.", "`ComandoEscritorioRemoto`, `EscritorioRemoto.jsx`"],
    ["RF15 Aviso con posposición", "Ventana W3 con cuenta regresiva, «Ejecutar ahora» y «Posponer 30 minutos» una sola vez.", "`notificador.py`, `ventana_aviso.py`"],
    ["RNF02 Servicio y token", "Servicio de Windows con inicio automático y token cifrado con DPAPI.", "`servicio_windows.py`, `almacen_token.py`"],
    ["RNF11 Ícono de bandeja", "Ícono permanente con la descripción de los datos recolectados.", "`bandeja.py`, `recursos/datos_recolectados.html`"],
], [3.2, 8.4, 4.4])
h(2, "5.4 Contrato de la API")
tabla("Endpoints de la API.", ["Método y ruta", "RF", "Autenticación"], [
    ["POST /api/agente/enrolamiento", "RF01", "Código de enrolamiento"],
    ["POST /api/agente/lecturas", "RF02", "Token del agente"],
    ["POST /api/agente/inventario · /estado-so", "RF03, RF04", "Token del agente"],
    ["GET /api/agente/comandos/pendientes", "RF08–RF12", "Token del agente"],
    ["POST /api/agente/comandos/{id}/resultado", "RF08–RF12, RF15", "Token del agente"],
    ["POST · GET /api/panel/sesion", "RF17", "Credenciales / sesión"],
    ["GET /api/panel/equipos · /{id} · /{id}/lecturas", "RF05, RF06", "Sesión"],
    ["POST /api/panel/equipos/{id}/comandos", "RF08–RF12", "Sesión + permiso del tipo"],
    ["GET /api/panel/comandos · /{id}; POST /{id}/cancelar · /{id}/terminar-sesion", "RF08, RF12", "Sesión"],
    ["GET /api/panel/catalogo", "RF09", "Sesión"],
    ["GET /api/panel/alertas", "RF16", "Sesión"],
    ["GET · PUT /api/panel/umbrales", "RF07", "Sesión de Administrador"],
    ["GET · POST · PUT /api/panel/usuarios; POST /{id}/desactivar", "RF13", "Sesión de Administrador"],
    ["GET /api/panel/bitacora · /bitacora/usuarios", "RF18", "Sesión"],
], [8.6, 3.4, 4.0])
par("La API no expone métodos de edición ni de borrado sobre la bitácora (RNF12, verificado en ST-08).")
h(2, "5.5 Interfaz")
par("Las pantallas del panel siguen los wireframes W1 y W2 del L4; las del L6 agregan el inventario, el estado de las actualizaciones, "
    "la instalación desde el catálogo y la sesión remota. El aviso al usuario final (W3) es una ventana del agente.")
figura(DOCS / "L6/capturas/panel_parque_200.jpg", "Parque con 200 equipos (W1): críticos primero y resumen por estado (RF05, RNF06, RNF08).", 15.9)
figura(DOCS / "L6/capturas/panel_detalle_acciones.jpg", "Detalle de un equipo (W2) con las cinco acciones habilitadas (RF06, RF08–RF12).", 15.9)
figura(DOCS / "L6/capturas/panel_inventario_actualizaciones.jpg", "Inventario con búsqueda, estado de las actualizaciones y órdenes con el desenlace del aviso (RF03, RF04, RF15).", 15.9)
figura(DOCS / "L6/capturas/panel_instalar_aplicacion.jpg", "Instalación desde el catálogo aprobado: avisa si la aplicación ya está instalada (RF09).", 15.9)
figura(DOCS / "L6/capturas/panel_bitacora.jpg", "Bitácora: una entrada por orden, con filtros y sin edición (RF14, RF18, RNF12).", 15.9)
F_W3A = figura(DOCS / "L6/evidencia/w3_aviso_reinicio.png", "Aviso W3 en el equipo real durante ST-02: cuenta regresiva y posposición disponible (RF15).", 10.5)
F_W3B = figura(DOCS / "L6/evidencia/w3_aviso_tras_posponer.png", "El mismo aviso 30 minutos después (8 s en la prueba): «Posponer» ya no está disponible.", 10.5)
h(2, "5.6 Cómo ejecutar el sistema")
par("Los README de `backend/`, `agent/` y `frontend/` explican la instalación y la configuración de cada pieza. En resumen:")
vinetas([
    "API: `python -m uvicorn app.main:app` desde `backend/` (crea las tablas, el catálogo y el administrador inicial). Datos de demostración: `python -m scripts.sembrar_demo`.",
    "Panel: `npm install` y `npm run dev` desde `frontend/`.",
    "Agente en modo de desarrollo: `python -m sentinela_agente --servidor <URL> --codigo <código>` desde `agent/`. Como servicio: `instalar_servicio.ps1` (requiere administrador).",
    "Pruebas: anexo A.",
])

# ============================================================================ 6. Plan de pruebas
h(1, "6. Plan de pruebas")
h(2, "6.1 Objetivo y alcance")
par("El plan verifica que SentinelaTI cumple los 18 RF y los 12 RNF de la ERS con evidencia reproducible. Cubre tres niveles "
    "(unitario, integración y sistema), prioriza los casos según el riesgo de cada requerimiento y define cómo se registran, "
    "corrigen y vuelven a probar los defectos. El esbozo del L5 (CP-01 a CP-33) se conserva y se amplía.")
h(2, "6.2 Niveles de prueba")
tabla("Estrategia por nivel.", ["Nivel", "Qué verifica", "Cómo", "Entorno", "Casos"], [
    ["Unitario", "Cada clase o servicio por separado, con particiones de equivalencia y valores límite.", "pytest; la API con su cliente de pruebas; dobles para la red y el sistema operativo.", "Base SQLite en memoria", "CP-01–CP-57 (las «U*» leen el equipo real)"],
    ["Integración", "El agente y la API juntos: contrato JSON, autenticación, cola y ciclo de las órdenes.", "El agente real habla con la API real dentro del mismo proceso, con una red que se puede cortar.", "Proceso único, red simulada", "IT-01–IT-08"],
    ["Sistema", "El sistema completo como lo usaría la organización, incluidos los RNF medibles.", "Uvicorn y el agente como procesos separados; la ventana W3 se opera desde otro proceso; HTTPS real.", "Equipo con Windows 11, modo seguro", "ST-01–ST-13"],
    ["Aceptación", "Criterios de la ERS que requieren usuarios o infraestructura dedicada.", "Planificadas para la VM y la presentación final (sección 6.9).", "VM Windows 10/11, 3 usuarios", "RNF02, RNF06, RNF09, RNF10"],
], [2.0, 4.6, 4.6, 2.4, 2.4])
h(2, "6.3 Entorno y datos de prueba")
vinetas([
    f"**Equipo:** Windows 11 Pro de 64 bits, 12 núcleos, Python {RESUMEN['python']}, Node 24; navegador Chromium del entorno de desarrollo.",
    "**Datos:** cada prueba de sistema crea su propia base SQLite temporal y su carpeta de datos del agente; la prueba de RNF08 siembra 200 equipos con `sembrar_demo --equipos 200`.",
    "**Oráculos independientes:** el inventario se compara con un script de PowerShell que lee el registro por su cuenta (`oraculo_aplicaciones.ps1`) y el estado de las actualizaciones, con una consulta propia a Windows Update.",
    "**Salvaguardas:** el agente corre siempre en modo seguro; las pruebas eliminan `SENTINELA_ACCIONES_REALES` del entorno antes de lanzarlo.",
])
h(2, "6.4 Priorización por riesgo")
par("Cada requerimiento recibe un **impacto** (qué tan grave es que falle: Alto 3, Medio 2, Bajo 1) y una **probabilidad** de "
    "defecto (Alta 3: código nuevo o que depende de Windows; Media 2; Baja 1: ya probado en el L5). Su producto da la prioridad: "
    "≥ 6 Crítica, 3–4 Alta, 2 Media y 1 Baja. Un caso de prueba hereda la prioridad más alta entre los requerimientos que verifica.")
filas = [[r, i, p, prioridad_de(r), motivo] for r, (i, p, motivo) in RIESGO.items()]
filas.sort(key=lambda f: (ORDEN_PRIORIDAD[f[3]], f[0]))
tabla("Riesgo de cada requerimiento y prioridad resultante.", ["Req.", "Impacto", "Prob.", "Prioridad", "Motivo"], filas,
      [1.4, 1.6, 1.4, 1.8, 9.8], colorear=(3,))
tabla("Qué exige cada prioridad.", ["Prioridad", "Niveles obligatorios", "Orden y repetición"], [
    ["Crítica", "Unitario + integración + sistema en el equipo real", "Se ejecutan primero; toda corrección vuelve a correr la suite completa."],
    ["Alta", "Unitario + sistema", "Segundo bloque; regresión en cada corrección del componente."],
    ["Media", "Unitario (sistema si es barato)", "Tercer bloque."],
    ["Baja", "Unitario", "Último bloque."],
], [2.2, 6.0, 7.8], colorear=(0,))
cuenta = defaultdict(int)
for i, req, *_ in CATALOGO:
    cuenta[prioridad_caso(req)] += 1
par(f"Aplicado al catálogo: {cuenta['Crítica']} casos unitarios de prioridad Crítica, {cuenta['Alta']} Alta, "
    f"{cuenta['Media']} Media y {cuenta['Baja']} Baja. Los requerimientos críticos se verificaron en los tres niveles (Tabla de la sección 8.1).")
h(2, "6.5 Criterios de entrada, salida y suspensión")
tabla("Criterios del plan.", ["Criterio", "Definición"], [
    ["Entrada", "El código compila y pasa el análisis estático (ESLint en el panel); existe al menos un caso por requerimiento a probar."],
    ["Salida", "100 % de los casos ejecutados aprobados; ningún defecto Crítico o Alto abierto; los RNF no verificables en este entorno quedan declarados con su plan."],
    ["Suspensión", "Un defecto Crítico detiene el nivel en curso hasta corregirlo (pasó con DEF-01: el sistema no se podía enrolar)."],
    ["Reanudación", "La corrección incluye una prueba de regresión que falla antes y pasa después, y se vuelve a correr la suite completa."],
], [2.6, 13.4])
h(2, "6.6 Técnicas de diseño de casos")
vinetas([
    "**Basadas en requerimientos:** al menos un caso por RF y por RNF verificable, con el criterio de aceptación de la ERS como resultado esperado.",
    "**Particiones de equivalencia y valores límite:** umbrales (CP-18, CP-21), uso de CPU (CP-14), intervalo (CP-29), nombre del formateo (CP-25), cantidad de aplicaciones del inventario (0, 2.000 y 2.001 en CP-36) y cantidad de actualizaciones pendientes (CP-38).",
    "**Escenarios de casos de uso:** el flujo principal y los alternativos de CU07 y CU08 (posponer, sin sesión abierta, ejecutar ahora) en CP-47, IT-02 y ST-02/ST-03.",
    "**Oráculo independiente:** el resultado se compara con otra fuente que no comparte código con el sistema (PowerShell y Windows Update en CP-50, ST-01c y ST-01d).",
    "**Regresión:** cada defecto tiene una prueba que lo reproduce (CP-35, CP-37, CP-50, CP-54, CP-55, CP-56).",
])
h(2, "6.7 Casos unitarios")
par("Los casos CP-01 a CP-33 vienen del L5; CP-34 a CP-57 se agregaron en el L6. El resultado proviene del XML JUnit de la última "
    "ejecución; entre paréntesis, las funciones de prueba aprobadas sobre las del caso (un caso puede tener varios valores de entrada).")
tabla("Catálogo de casos unitarios, prioridad y resultado.", ["ID", "Req.", "Objetivo", "Nivel", "Prioridad", "Resultado"],
      [[i, req, obj, niv, prioridad_caso(req), resultado_caso(i)] for i, req, obj, niv, _ in CATALOGO],
      [1.3, 2.4, 7.2, 1.0, 1.7, 2.4], tam=8, colorear=(4, 5))
h(2, "6.8 Casos de integración")
tabla("Casos de integración agente ↔ API.", ["ID", "Req.", "Escenario", "Prioridad", "Resultado"],
      [[i, req, obj, prioridad_caso(req), resultado_caso(i)] for i, req, obj in CASOS_IT],
      [1.3, 3.0, 7.6, 1.7, 2.4], tam=8, colorear=(3, 4))
h(2, "6.9 Casos de sistema")
par("Cada caso de sistema levanta la API con Uvicorn y ejecuta el agente real (`python -m sentinela_agente`) como procesos "
    "separados. Los resultados de la sección 7.2 se leen de la evidencia JSON que deja cada script.")
tabla("Casos de sistema: procedimiento y resultado esperado.", ["ID", "Req.", "Procedimiento", "Resultado esperado"], [
    ["ST-01", "RF01–RF04", "Un ciclo del agente sobre una API vacía.", "El equipo aparece antes de 5 min con sus 5 métricas; el inventario coincide con el de Windows y el estado con Windows Update."],
    ["ST-02", "RF15, RF08, RF14", "Orden de reinicio; la prueba pulsa «Posponer» y deja correr el segundo aviso.", "El aviso reaparece sin «Posponer»; la orden se ejecuta y registra «Pospuesto»."],
    ["ST-03", "RF15, RF08", "Orden de apagado; la prueba pulsa «Ejecutar ahora».", "Se ejecuta sin esperar la cuenta regresiva."],
    ["ST-04", "RF09, RF03", "Instalar 7-Zip desde el catálogo y una aplicación que no está en él.", "La segunda se rechaza (422); la primera se ejecuta y el inventario se reenvía."],
    ["ST-05", "RF10", "Actualización del SO.", "Recorre sus estados con aviso y queda marcada como simulada."],
    ["ST-06", "RF12", "Sesión de escritorio remoto.", "El agente la acepta; el técnico la termina; inicio y fin registrados."],
    ["ST-07", "RF11, RNF07", "Formateo con Técnico, con el nombre mal escrito y con Administrador.", "403, 422 y ejecución simulada."],
    ["ST-08", "RF14, RF18, RNF12", "Revisar la bitácora tras ST-02 a ST-07.", "Una entrada completa por orden, filtros correctos, solo GET."],
    ["ST-09", "RNF03", "Agente en operación normal durante 60 minutos.", "CPU promedio ≤ 2 % y RAM promedio ≤ 100 MB."],
    ["ST-10", "RNF04, RF02", "Lecturas cada minuto; la API se detiene 6 minutos y vuelve.", "Las lecturas del corte llegan con su marca original, sin pérdidas ni duplicados."],
    ["ST-11", "RNF08, RF05", "Base con 200 equipos: API (20 repeticiones por consulta) y panel en el navegador.", "El listado se ve en 3 s o menos."],
    ["ST-12", "RNF01", "API con TLS y certificado propio; el tráfico del agente pasa por un proxy que lo captura.", "Enrolamiento por HTTPS; sin certificado, rechazo; TLS 1.1 rechazado; ningún dato en texto plano; 401 sin token."],
    ["ST-13", "RF09", "`winget show` de cada aplicación del catálogo (solo consulta).", "Las 8 existen en el repositorio de winget."],
], [1.3, 2.4, 6.0, 6.3], tam=8)
h(2, "6.10 Pruebas no ejecutadas en este entorno")
tabla("Pruebas planificadas que requieren otro entorno.", ["Prueba", "Req.", "Por qué no se ejecutó", "Cómo se ejecutará"], [
    ["Servicio con cuenta estándar: detener y desinstalar → acceso denegado", "RNF02", "Requiere una VM con una cuenta sin privilegios; el equipo de desarrollo es de un integrante.", "VM Windows 11: `instalar_servicio.ps1` como administrador; luego `sc stop` y desinstalar con la cuenta estándar."],
    ["Reinicio, apagado e instalación con efecto real", "RF08, RF09", "El modo seguro lo impide en equipos personales (L1).", "VM con `SENTINELA_ACCIONES_REALES=1`."],
    ["Prueba con 3 usuarios: identificar críticos en < 10 s", "RNF06", "Requiere participantes.", "Antes de la presentación final (LAB7)."],
    ["Windows 10 22H2 y Edge/Firefox", "RNF09", "Una sola versión de Windows y un navegador disponibles.", "VM con Windows 10 y el panel en los tres navegadores."],
    ["Base PostgreSQL", "RNF10", "No hay PostgreSQL en el equipo de desarrollo.", "Contenedor PostgreSQL 16 con `SENTINELA_BD_URL`; volver a correr la suite."],
    ["Corte de 2 horas con lecturas cada 5 minutos", "RNF04", "Se ejecutó a escala (6 min, lecturas cada minuto): mismo mecanismo.", "VM con la red desconectada 2 h."],
], [4.2, 1.6, 5.0, 5.2], tam=8)

# ============================================================================ 7. Ejecución y evidencia
h(1, "7. Ejecución y evidencia")
h(2, "7.1 Pruebas automatizadas")
tabla(f"Resultado de las pruebas automatizadas ({RESUMEN['fecha'][:10]}).", ["Suite", "Contenido", "Pruebas", "Aprobadas", "Fallidas", "Tiempo"],
      [[f"`{s['suite']}/`", s["descripcion"], s["total"], s["aprobadas"], s["fallidas"], f"{num(s['segundos'])} s"] for s in RESUMEN["suites"]]
      + [["Total", "", TOTAL_AUTOMATIZADAS, APROBADAS_AUTOMATIZADAS, TOTAL_AUTOMATIZADAS - APROBADAS_AUTOMATIZADAS, ""]],
      [2.2, 7.0, 1.6, 1.8, 1.6, 1.8])
par("La evidencia está en `docs/L6/evidencia/junit_*.xml` y se regenera con `python sistema/ejecutar_pruebas.py`.")
h(2, "7.2 Pruebas de sistema")
tabla("Resultado de las pruebas de sistema en el equipo real.", ["ID", "Req.", "Verificación", "Obtenido", "Resultado"],
      [[r["id"], r["requisitos"], r["descripcion"], r["obtenido"], "Aprobada" if r["aprobada"] else "Fallida"] for r in SISTEMA],
      [1.3, 1.9, 4.2, 6.9, 1.7], tam=7.5, colorear=(4,))
h(2, "7.3 Consumo del agente (RNF03)")
figura(DOCS / "L6/img/rnf03_consumo.png", f"Consumo del agente durante 60 minutos (ST-09). Los picos de RAM son los procesos de PowerShell del ciclo diario; el promedio queda en {num(ST_MEDIO['ram_promedio_mb'])} MB.", 15.9)
h(2, "7.4 Registro de defectos")
par("Todo resultado distinto del esperado se registró como defecto con su severidad (Crítica: el sistema no cumple su función "
    "principal; Alta: un requerimiento falla o el agente se detiene; Media: falla parcial o en un criterio de verificación; Baja: "
    "detalle sin efecto funcional), el nivel de prueba que lo encontró, su causa y su corrección.")
tabla("Defectos encontrados.", ["ID", "Sev.", "Detectado en", "Componente", "Síntoma", "Causa"],
      [f[:6] for f in DEFECTOS], [1.3, 1.4, 2.7, 3.0, 4.2, 3.4], tam=7.5, colorear=(1,))
h(2, "7.5 Ciclo de corrección y re-ejecución")
par("Cada defecto siguió el mismo ciclo, cuyo cumplimiento muestra la tabla siguiente:")
numeros([
    "**Reproducir:** escribir o identificar la prueba que falla por el defecto.",
    "**Registrar:** ID, severidad, nivel que lo detectó, síntoma y causa (Tabla anterior).",
    "**Corregir** en el componente responsable, sin tocar la prueba.",
    "**Comprobar la regresión:** la prueba del defecto pasa (y, cuando se pudo, se mostró que fallaba sin la corrección).",
    "**Re-ejecutar** la suite completa del nivel y las de los niveles inferiores, para descartar efectos colaterales.",
])
tabla("Corrección y re-ejecución de cada defecto.", ["ID", "Corrección", "Prueba de regresión", "Re-ejecución", "Estado"],
      [[f[0], f[6], f[7], f[8], "Cerrado"] for f in DEFECTOS], [1.3, 6.2, 2.6, 4.4, 1.5], tam=8)
par("Durante la preparación de las pruebas de sistema también hubo incidentes en las propias herramientas de prueba, que no son "
    "defectos del producto pero se registran para que otro equipo no los repita:")
tabla("Incidentes de las herramientas de prueba.", ["Incidente", "Solución"], [
    ["El oráculo de PowerShell escrito en línea devolvía una lista vacía (comillas y caracteres especiales).", "Se movió a un archivo propio, `agent/tests/oraculo_aplicaciones.ps1`."],
    ["La consola de Windows no podía imprimir caracteres del resultado (cp1252).", "La salida de los scripts de sistema se fuerza a UTF-8."],
    ["Una cuenta regresiva de 6 s era más corta que la automatización del segundo aviso.", "Se usan 10 s en las pruebas (300 s en producción)."],
], [9.0, 7.0], tam=8)
h(2, "7.6 Verificación de la documentación")
par("Antes de entregar, un script revisó este documento contra el código y la ERS: cada mensaje de los diagramas de secuencia "
    "existe como operación de la clase receptora, cada clase de los diagramas existe en el código, cada RF y RNF aparece en la "
    "matriz de la sección 8 con al menos una prueba, y la numeración de tablas y figuras es correlativa.")

# ============================================================================ 8. Trazabilidad de punta a punta
h(1, "8. Trazabilidad de punta a punta")
h(2, "8.1 Requerimientos funcionales")
DISENO_RF = {
    "RF01": ("ServicioEnrolamiento, Equipo, TokenAgente, AlmacenToken", "`servicio_enrolamiento.py`, `agente.py::enrolar`, `recolectores.py`"),
    "RF02": ("RecolectorMetricas, ColaLocalLecturas, ServicioRecepcionDatos, Lectura", "`recolectores.py`, `cola_local.py`, `servicio_recepcion_datos.py`"),
    "RF03": ("RecolectorInventario, Inventario, AplicacionInstalada", "`recolectores.py::leer_inventario`, `monitoreo.py`"),
    "RF04": ("RecolectorActualizaciones, EstadoActualizacionSO", "`recolectores.py::RecolectorActualizaciones`"),
    "RF05": ("ParqueComputacional, EquipoRepository", "`parque_computacional.py`, `Parque.jsx`"),
    "RF06": ("ParqueComputacional, Lectura, Inventario", "`parque_computacional.py`, `DetalleEquipo.jsx`"),
    "RF07": ("ServicioConfiguracion, Umbral", "`servicio_configuracion.py`, `Umbrales.jsx`"),
    "RF08": ("ComandoReinicioApagado, ServicioAcciones, EjecutorReinicioApagado", "`acciones.py`, `servicio_acciones.py`, `ejecutores.py`"),
    "RF09": ("ComandoInstalacionApp, CatalogoAplicaciones, EjecutorInstalacion", "`acciones.py`, `ejecutores.py::EjecutorInstalacion`"),
    "RF10": ("ComandoActualizacionSO, EjecutorSimulado", "`acciones.py`, `ejecutores.py::EjecutorSimulado`"),
    "RF11": ("ComandoFormateo, EjecutorSimulado", "`acciones.py::ComandoFormateo`"),
    "RF12": ("ComandoEscritorioRemoto, EjecutorSimulado", "`acciones.py`, `EscritorioRemoto.jsx`"),
    "RF13": ("ServicioUsuarios, Usuario", "`servicio_usuarios.py`, `Usuarios.jsx`"),
    "RF14": ("BitacoraAuditoria, EntradaBitacora", "`bitacora_auditoria.py`, `auditoria.py`"),
    "RF15": ("NotificadorUsuario, PresentadorAviso, AvisoUsuario", "`notificador.py`, `ventana_aviso.py`"),
    "RF16": ("GestorAlertas, Alerta, Umbral", "`gestor_alertas.py`, `servicio_disponibilidad.py`"),
    "RF17": ("ServicioAutenticacion, Sesion", "`servicio_autenticacion.py`, `dependencias.py`"),
    "RF18": ("BitacoraAuditoria, FiltroBitacora", "`bitacora_auditoria.py::consultar`, `Bitacora.jsx`"),
}


def resultado_req(req):
    casos = CASOS_POR_REQ.get(req, [])
    ok = all((resultado_caso(c).startswith("Aprobado") if c.startswith(("CP", "IT"))
              else any(s["aprobada"] for s in SISTEMA if s["id"].startswith(c))) for c in casos)
    return casos, ("Aprobado" if casos and ok else "Pendiente")


def compactar(casos):
    def clave(c):
        return (c[:2], int(re.search(r"\d+", c).group()), c)
    casos = sorted(set(casos), key=clave)
    return ", ".join(casos)


filas = []
for rf in RF:
    casos, res = resultado_req(rf)
    filas.append([rf, ", ".join(RF_CU.get(rf, [])), DISENO_RF[rf][0], DISENO_RF[rf][1], compactar(casos), prioridad_de(rf),
                  res if rf not in SIMULADOS else f"{res} (simulado)"])
tabla("Matriz de trazabilidad de los RF: caso de uso → diseño → código → pruebas → resultado.",
      ["RF", "CU", "Clases (diseño)", "Código", "Pruebas", "Prior.", "Resultado"], filas,
      [1.1, 1.3, 3.4, 3.8, 3.9, 1.3, 1.6], tam=7, colorear=(5, 6))
h(2, "8.2 Requerimientos no funcionales")
DISENO_RNF = {"RNF01": "D1; TLS, token por agente con hash, JWT", "RNF02": "D3; servicio LocalSystem, DPAPI", "RNF03": "D4; recolección acotada",
              "RNF04": "D5; ColaLocalLecturas, AJ8", "RNF05": "D4; esquemas cerrados (sin campos extra)", "RNF06": "D6; severidad y tarjetas en W1",
              "RNF07": "D7; Permiso, autorizar()", "RNF08": "D6; listado paginado ≤ 100", "RNF09": "D8; Windows solo en el agente",
              "RNF10": "D9; Python, FastAPI, React, PostgreSQL por URL", "RNF11": "D10; bandeja.py y W3", "RNF12": "D11; contrato sin edición ni borrado"}
# RNF09 y RNF10 no tienen un caso propio: se verifican por el entorno en que corren las demás pruebas
PRUEBAS_EXTRA_RNF = {
    "RNF09": "ST-01 a ST-13 en Windows 11; ST-11b en Chromium. Windows 10, Edge y Firefox: pendiente (6.10)",
    "RNF10": "CP-01 a CP-57 e IT-01 a IT-08 sobre SQLite con el mismo código. PostgreSQL: pendiente (6.10)",
}
filas = []
for rnf in RNF:
    casos, _ = resultado_req(rnf)
    filas.append([rnf, RNF_CU.get(rnf, ""), DISENO_RNF[rnf], compactar(casos) or PRUEBAS_EXTRA_RNF.get(rnf, "—"),
                  prioridad_de(rnf), ESTADO_RNF[rnf]])
tabla("Matriz de trazabilidad de los RNF: decisión de diseño → pruebas → resultado.",
      ["RNF", "CU", "Diseño", "Pruebas", "Prior.", "Resultado"], filas, [1.3, 2.6, 4.4, 4.4, 1.4, 1.9], tam=7, colorear=(4, 5))
h(2, "8.3 Un recorrido completo: RF15")
par("Como ejemplo de cómo se lee el hilo, el aviso al usuario final se puede seguir desde el problema hasta la evidencia:")
numeros([
    "**Problema (L1):** las acciones remotas interrumpen al trabajador; el análisis socio-técnico identificó el rechazo a una herramienta percibida como invasiva.",
    "**Requerimiento (L2):** RF15 exige un aviso de 5 minutos con la acción y la posibilidad de posponer una sola vez 30 minutos; lo realiza CU08, incluido por CU07.",
    "**Modelo (L3–L4):** AvisoUsuario en el dominio, NotificadorUsuario en el agente y el wireframe W3; la decisión D10 pide lenguaje simple.",
    f"**Diseño final (L6):** AJ11 y AJ12 llevan el aviso a un proceso propio con un PresentadorAviso intercambiable (Figuras {F_AGE2} y {F_CU08}).",
    "**Código:** `agent/sentinela_agente/notificador.py`, `ventana_aviso.py` y `backend/app/dominio/acciones.py::registrar_aviso`.",
    "**Pruebas:** CP-45, CP-47, CP-54 y CP-55 (unitarias), IT-02 (integración), ST-02 y ST-03 (sistema).",
    f"**Evidencia:** las pruebas de sistema encontraron DEF-03 y DEF-04; tras corregirlos, ST-02 y ST-03 se aprobaron, y las Figuras {F_W3A} y {F_W3B} muestran el aviso real en el equipo.",
])

# ============================================================================ 9. Limitaciones
h(1, "9. Limitaciones, riesgos y trabajo futuro")
h(2, "9.1 Limitaciones de la verificación")
vinetas([
    "**RNF02:** el servicio y el cifrado del token están implementados y probados, pero el criterio de la ERS (una cuenta estándar no puede detener ni desinstalar el agente) exige una VM con esa cuenta.",
    "**RNF06 y RNF09:** el listado muestra primero los críticos y responde en menos de un segundo, pero la prueba con 3 usuarios y la matriz de versiones de Windows y navegadores quedan para la VM y el LAB7.",
    "**RNF10:** el código es independiente del motor (las pruebas corren sobre SQLite); falta correr la suite sobre PostgreSQL. La rama del L6 se integra a `main` por pull request revisado.",
    "**Acciones con efecto real:** reinicio, apagado e instalación se probaron en modo seguro; su efecto real se probará en la VM.",
    "**Escala de RNF04:** el corte se probó durante 6 minutos con lecturas cada minuto, no 2 horas cada 5 minutos; el mecanismo y la retención de 72 h (CP-30) son los mismos.",
    "**Temperatura:** en el equipo de pruebas Windows no expone la zona térmica y el agente la informa como «no disponible», contingencia que definió el L1.",
])
h(2, "9.2 Riesgos para la operación")
tabla("Riesgos que quedan al cierre.", ["Riesgo", "Prob.", "Efecto", "Mitigación"], [
    ["Una aplicación del catálogo cambia su identificador en winget", "Media", "Tolerable", "ST-13 se puede correr antes de cada despliegue; el catálogo se edita sin cambiar código."],
    ["Windows Update tarda en responder (≈10 s en el equipo de pruebas)", "Media", "Insignificante", "Solo en el ciclo diario y en un hilo propio; no afecta las lecturas."],
    ["Un agente con un reloj desfasado envía lecturas «del futuro»", "Baja", "Tolerable", "La API rechaza marcas de tiempo futuras con tolerancia (CP-14, CP-38b)."],
    ["Credenciales de un técnico comprometidas", "Baja", "Serio", "Bloqueo tras 5 intentos, permisos por rol, bitácora inmutable y formateo exclusivo del Administrador."],
], [5.4, 1.4, 2.0, 7.2])
h(2, "9.3 Trabajo futuro")
vinetas([
    "Ejecutar las pruebas de la sección 6.10 en una VM con Windows 10 y 11.",
    "Pasar RF10 y RF12 de simulados a reales (Windows Update Agent y un protocolo de escritorio remoto), cambiando solo sus ejecutores (D12).",
    "Empaquetar el agente como instalador MSI firmado para su despliegue masivo.",
])

# ============================================================================ 10. Cumplimiento
h(1, "10. Cumplimiento del enunciado del LAB6")
tabla("Exigencias del enunciado y dónde se cumplen.", ["Exigencia", "Dónde se cumple"], [
    ["Plan de pruebas que cubra unitarias, integración y sistema", "Sección 6.2 (estrategia), 6.7 (CP), 6.8 (IT) y 6.9 (ST)."],
    ["Trazabilidad explícita caso de prueba → requerimiento", "Columna «Req.» de las Tablas de casos y matrices de la sección 8."],
    ["Priorización de casos según criticidad o riesgo (nivel destacado)", "Sección 6.4: riesgo por requerimiento, prioridad heredada por cada caso y lo que exige cada nivel."],
    ["Evidencia de ejecución: resultados", "Secciones 7.1–7.3 y `docs/L6/evidencia` (JUnit, JSON y capturas)."],
    ["Defectos encontrados, ciclo de corrección y re-ejecución", "Secciones 7.4 y 7.5 (DEF-01 a DEF-06)."],
    ["Documentación técnica final que integra L1 a L5 con trazabilidad", "Secciones 2 a 5 (cada laboratorio en su eslabón) y sección 8 (matriz de punta a punta)."],
    ["Calidad para presentarse a un cliente", "Resumen del estado final (1.3), limitaciones declaradas (9) y anexo de reproducción (A)."],
    ["Base para la presentación final (LAB7)", "Recorrido de RF15 (8.3), capturas del sistema funcionando y pruebas pendientes para la demostración (6.10)."],
], [6.4, 9.6])

h(1, "11. Referencias")
vinetas([
    "Macías, J. (2026). Enunciado LAB6: Plan de pruebas y documentación técnica final. Departamento de Ingeniería Informática, USACH.",
    "SentinelaTI (2026). Laboratorios 1 (Definición y planificación), 2 (ERS v1.0), 3 (Modelado UML), 4 (Arquitectura, diseño OO y wireframe) y 5 (Prototipo y esbozo del plan de pruebas).",
    "Sommerville, I. (2011). Ingeniería de Software (9.ª ed.). Pearson. Capítulo 8: pruebas de desarrollo, de versión y de usuario.",
    "Myers, G., Sandler, C. y Badgett, T. (2011). The Art of Software Testing (3.ª ed.). Wiley.",
    "ISO/IEC/IEEE 29119-3:2021. Software testing — Part 3: Test documentation.",
    "Microsoft (2026). Documentación de winget, Windows Update Agent API, DPAPI y Windows Terminal Services (WTSSendMessage).",
    "Ley N.º 19.628 sobre protección de la vida privada y Ley N.º 21.719; Código del Trabajo, art. 154 bis.",
])

h(1, "Anexo A. Cómo reproducir las pruebas")
par("Desde la raíz del repositorio, con el entorno virtual `.venv` creado e instaladas las dependencias de `backend/` y `agent/`:")
tabla("Comandos para reproducir cada nivel.", ["Nivel", "Comando", "Duración aprox."], [
    ["Unitarias e integración (con XML JUnit)", "`python sistema/ejecutar_pruebas.py`", "2 min"],
    ["Sistema: flujo completo ST-01 a ST-08", "`python sistema/st_flujo_completo.py`", "4 min (abre la ventana W3)"],
    ["Sistema: RNF03 (ST-09)", "`python sistema/st_rnf03_consumo_agente.py 60`", "60 min"],
    ["Sistema: ST-10 a ST-13", "`python sistema/st_no_funcionales.py [ST-10 …]`", "12 min (ST-10) y 1 min el resto"],
    ["Gráfico de RNF03", "`python sistema/grafico_rnf03.py`", "segundos"],
    ["Este documento", "`python docs/L6/generar_documento_l6.py .`", "segundos"],
], [5.0, 7.6, 3.4])

SALIDA.parent.mkdir(parents=True, exist_ok=True)
d.save(str(SALIDA))
print("Tablas:", n_tabla, "Figuras:", n_figura, "→", SALIDA)
