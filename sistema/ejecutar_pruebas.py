"""Ejecuta las suites automatizadas (unitarias del backend y del agente, e integración) y deja su resultado
en docs/L6/evidencia: un XML JUnit por suite y un resumen JSON que lee el generador del documento.

Uso: python sistema/ejecutar_pruebas.py
"""
import json
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
RAIZ = Path(__file__).resolve().parents[1]
PYTHON = RAIZ / ".venv" / "Scripts" / "python.exe"
EVIDENCIA = RAIZ / "docs" / "L6" / "evidencia"
SUITES = [("backend", "Unitarias e integración por capas del servidor (API, servicios, dominio, repositorios)"),
          ("agent", "Unitarias del agente y pruebas sobre el equipo Windows real"),
          ("integracion", "Integración agente ↔ API (procesos en memoria, red simulada)")]


def main():
    EVIDENCIA.mkdir(parents=True, exist_ok=True)
    resumen = {"fecha": datetime.now().isoformat(timespec="seconds"), "python": sys.version.split()[0], "suites": []}
    for carpeta, descripcion in SUITES:
        xml = EVIDENCIA / f"junit_{carpeta}.xml"
        inicio = time.monotonic()
        r = subprocess.run([str(PYTHON), "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={xml}"],
                           cwd=RAIZ / carpeta, capture_output=True, text=True, encoding="utf-8", errors="replace")
        raiz = ET.parse(xml).getroot()
        s = raiz if raiz.tag == "testsuite" else raiz.find("testsuite")
        total, fallas, errores, omitidas = (int(s.get(k, 0)) for k in ("tests", "failures", "errors", "skipped"))
        resumen["suites"].append({"suite": carpeta, "descripcion": descripcion, "total": total,
                                  "aprobadas": total - fallas - errores - omitidas, "fallidas": fallas + errores,
                                  "omitidas": omitidas, "segundos": round(time.monotonic() - inicio, 1),
                                  "ultima_linea": r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""})
        print(f"{carpeta}: {resumen['suites'][-1]['ultima_linea']}")
    (EVIDENCIA / "resumen_pruebas_automatizadas.json").write_text(
        json.dumps(resumen, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
