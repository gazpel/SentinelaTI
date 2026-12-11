"""Revisa la documentación del L6 contra el código antes de entregarla.

1. Cada clase de los diagramas de clases del L6 existe en el código.
2. Cada operación de esas clases existe en el código (camelCase del diseño → snake_case de Python).
3. Cada mensaje de la secuencia de CU08 existe como operación del participante que lo recibe.
4. Tablas y figuras del documento numeradas sin saltos, y toda referencia «Tabla N» / «Figura N» existe.
5. Los 18 RF y 12 RNF aparecen en las matrices de trazabilidad con al menos una prueba.

Uso: python docs/L6/verificar_documento.py <raíz del repo>   (código de salida 1 si algo falla)
"""
import re
import sys
from pathlib import Path

import docx

REPO = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
UML = REPO / "docs/uml"
DOC = REPO / "docs/L6/L6 - SentinelaTI - Plan de pruebas y documentación técnica final.docx"
FUENTES = list((REPO / "backend/app").rglob("*.py")) + list((REPO / "agent/sentinela_agente").rglob("*.py"))
CODIGO = {p: p.read_text(encoding="utf-8") for p in FUENTES}
TODO = "\n".join(CODIGO.values())
# Clases del diseño que en el código tienen otro nombre o son artefactos (no clases)
ALIAS = {"ServicioSentinela": "ServicioSentinela", "Tecnico": "Tecnico"}
OPERACIONES_DE_FRAMEWORK = {"SvcDoRun", "SvcStop"}  # las define pywin32 (ServiceFramework)
problemas: list[str] = []


def snake(nombre: str) -> str:
    s = re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", nombre)
    return s.lower().replace("s_o", "so").replace("_i_p", "_ip")


def cuerpo_de_clase(clase: str) -> str | None:
    m = re.search(rf"^class {clase}\b.*?(?=^class |\Z)", TODO, re.S | re.M)
    return m.group(0) if m else None


def existe_operacion(clase: str, op: str) -> bool:
    candidatos = {snake(op), op, snake(op).replace("_s_o", "_so"), "__init__" if op == clase else op}
    cuerpo = cuerpo_de_clase(clase) or ""
    if any(re.search(rf"def {re.escape(c)}\b", cuerpo) for c in candidatos):
        return True
    # operación heredada: se busca en las clases base declaradas en el código
    base = re.search(rf"^class {clase}\((\w+)", TODO, re.M)
    return bool(base) and base.group(1) not in ("Base", "ABC", "Exception") and existe_operacion(base.group(1), op)


# ------------------------------------------------------------------ 1 y 2: diagramas de clases
for puml in sorted(UML.glob("clases_*l6*.puml")):
    texto = puml.read_text(encoding="utf-8")
    for m in re.finditer(r"^\s*(?:abstract class|class|interface|enum)\s+(\w+)(?:\s+<<(\w+)>>)?\s*(\{(.*?)^\s*\})?",
                         texto, re.S | re.M):
        clase, estereotipo, _, miembros = m.groups()
        if estereotipo == "ref":
            continue
        clase_codigo = ALIAS.get(clase, clase)
        if not re.search(rf"^class {clase_codigo}\b", TODO, re.M):
            problemas.append(f"{puml.name}: la clase {clase} no existe en el código")
            continue
        for op in re.findall(r"^\s*[+#-]\s*(?:\{\w+\}\s*)?(\w+)\(", miembros or "", re.M):
            if op in OPERACIONES_DE_FRAMEWORK or op[0].isupper() and op != clase and op in ("SvcDoRun", "SvcStop"):
                continue
            if not existe_operacion(clase_codigo, op):
                problemas.append(f"{puml.name}: {clase}.{op}() no existe en el código")

# ------------------------------------------------------------------ 3: mensajes de la secuencia de CU08
seq = (UML / "secuencia_cu08_l6_aviso.puml").read_text(encoding="utf-8")
participantes = {alias: re.sub(r"\\n", "", nombre).split(":")[-1]
                 for nombre, alias in re.findall(r'(?:participant|boundary|control|entity|actor)\s+"([^"]+)"\s+as\s+(\w+)', seq)}
for origen, destino, mensaje in re.findall(r"^\s*(\w+)\s*->\s*(\w+)\s*:\s*(.+)$", seq, re.M):
    op = re.match(r"(\w+)\(", mensaje)
    clase = participantes.get(destino, "")
    if not op or not clase or not clase[0].isupper() or " " in clase:
        continue  # respuestas, actores y el proceso de la ventana (mensajes de interfaz)
    if not existe_operacion(clase, op.group(1)):
        if origen == destino and op.group(1) == "esperar":
            continue  # espera inyectada (self._esperar) del notificador
        problemas.append(f"secuencia CU08: {clase}.{op.group(1)}() no existe en el código")

# ------------------------------------------------------------------ 4 y 5: el documento
d = docx.Document(str(DOC))
parrafos = [p.text for p in d.paragraphs]
celdas = [c.text for t in d.tables for r in t.rows for c in r.cells]
tablas = [int(m.group(1)) for p in parrafos if (m := re.match(r"Tabla (\d+)\. ", p))]
figuras = [int(m.group(1)) for p in parrafos if (m := re.match(r"Figura (\d+)\. ", p))]
if tablas != list(range(1, len(tablas) + 1)):
    problemas.append(f"numeración de tablas con saltos: {tablas}")
if figuras != list(range(1, len(figuras) + 1)):
    problemas.append(f"numeración de figuras con saltos: {figuras}")
for texto in parrafos + celdas:
    for tipo, n in re.findall(r"\b(Tabla|Figura|Figuras|Fig\.)\s+(\d+)", texto):
        limite = len(tablas) if tipo == "Tabla" else len(figuras)
        if int(n) > limite:
            problemas.append(f"referencia a {tipo} {n} inexistente: «{texto[:60]}»")
if any("[falta la imagen" in p for p in parrafos):
    problemas.append("el documento tiene imágenes faltantes (se generó con BORRADOR=1)")
matrices = {t.rows[0].cells[0].text: t for t in d.tables if t.rows[0].cells[0].text in ("RF", "RNF")
            and "Pruebas" in [c.text for c in t.rows[0].cells]}
for clave, total in (("RF", 18), ("RNF", 12)):
    t = matrices.get(clave)
    if not t:
        problemas.append(f"no se encontró la matriz de trazabilidad de {clave}")
        continue
    col = [c.text for c in t.rows[0].cells].index("Pruebas")
    filas = {r.cells[0].text: r.cells[col].text for r in t.rows[1:]}
    if len(filas) != total:
        problemas.append(f"la matriz de {clave} tiene {len(filas)} filas, no {total}")
    for req, pruebas in filas.items():
        if not re.search(r"(CP|IT|ST)-\d+", pruebas):
            problemas.append(f"{req} no tiene pruebas en la matriz")
cus = set(re.findall(r"CU\d{2}", " ".join(celdas)))
if len(cus) != 11:
    problemas.append(f"casos de uso citados en tablas: {sorted(cus)}")

print(f"Tablas: {len(tablas)} · Figuras: {len(figuras)} · Diagramas revisados: {len(list(UML.glob('clases_*l6*.puml')))} + CU08")
if problemas:
    print("\n".join(f"  ✗ {p}" for p in problemas))
    sys.exit(1)
print("  ✓ Sin problemas")
