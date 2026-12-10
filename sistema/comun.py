"""Utilidades de las pruebas de sistema: levantan la API real (uvicorn) y el agente real como procesos
separados, igual que en una instalación, y dejan la evidencia en docs/L6/evidencia.

Las pruebas de sistema se ejecutan en el equipo de desarrollo con el agente en modo seguro (sin
SENTINELA_ACCIONES_REALES): no se reinicia el equipo ni se instalan aplicaciones."""
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import httpx

RAIZ = Path(__file__).resolve().parents[1]
PYTHON = RAIZ / ".venv" / "Scripts" / "python.exe"
EVIDENCIA = RAIZ / "docs" / "L6" / "evidencia"
CODIGO = "SENTINELA-SISTEMA-2026"
ADMIN = ("admin@sistema.local", "Admin.Sistema1")


def guardar_evidencia(nombre: str, datos: dict) -> Path:
    EVIDENCIA.mkdir(parents=True, exist_ok=True)
    datos = {"fecha": datetime.now().isoformat(timespec="seconds"), "equipo": os.environ.get("COMPUTERNAME"), **datos}
    ruta = EVIDENCIA / f"{nombre}.json"
    ruta.write_text(json.dumps(datos, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return ruta


@contextmanager
def api(puerto: int, bd: Path | None = None, extra_env: dict | None = None, ssl: tuple[Path, Path] | None = None):
    """Levanta la API en un proceso aparte con una base SQLite propia y espera a que responda."""
    carpeta = Path(tempfile.mkdtemp(prefix="sentinela_sistema_"))
    bd = bd or carpeta / "sistema.sqlite3"
    env = {**os.environ, "SENTINELA_BD_URL": f"sqlite:///{bd.as_posix()}", "SENTINELA_CODIGO_ENROLAMIENTO": CODIGO,
           "SENTINELA_ADMIN_CORREO": ADMIN[0], "SENTINELA_ADMIN_CLAVE": ADMIN[1],
           "SENTINELA_SECRETO_JWT": "secreto-de-las-pruebas-de-sistema-0123456789", **(extra_env or {})}
    args = [str(PYTHON), "-m", "uvicorn", "app.main:app", "--port", str(puerto), "--log-level", "warning"]
    esquema = "http"
    if ssl:
        args += ["--ssl-certfile", str(ssl[0]), "--ssl-keyfile", str(ssl[1])]
        esquema = "https"
    proceso = subprocess.Popen(args, cwd=RAIZ / "backend", env=env, stdout=subprocess.DEVNULL,
                               stderr=open(carpeta / "api.log", "w", encoding="utf-8"))
    url = f"{esquema}://127.0.0.1:{puerto}"
    try:
        for _ in range(100):
            try:
                if httpx.get(f"{url}/api/salud", verify=False, timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.2)
        else:
            raise RuntimeError("La API no respondió")
        yield url, proceso, carpeta
    finally:
        proceso.terminate()
        proceso.wait(10)


def sesion(url: str, correo: str = ADMIN[0], clave: str = ADMIN[1]) -> httpx.Client:
    token = httpx.post(f"{url}/api/panel/sesion", json={"correo": correo, "clave": clave}, verify=False).json()["token"]
    return httpx.Client(base_url=f"{url}/api/panel", headers={"Authorization": f"Bearer {token}"}, verify=False, timeout=30)


def crear_tecnico(admin: httpx.Client, url: str) -> httpx.Client:
    admin.post("/usuarios", json={"nombre": "Técnico Sistema", "correo": "tec@sistema.local", "rol": "Tecnico",
                                  "clave": "Tecnico.Sis1"})
    return sesion(url, "tec@sistema.local", "Tecnico.Sis1")


def agente(url: str, datos: Path, *extra: str, env: dict | None = None, esperar: bool = True, **kw):
    """Ejecuta el agente real (``python -m sentinela_agente``) con su propia carpeta de datos."""
    args = [str(PYTHON), "-m", "sentinela_agente", "--servidor", url, "--codigo", CODIGO, "--datos", str(datos), *extra]
    entorno = {**os.environ, **(env or {})}
    entorno.pop("SENTINELA_ACCIONES_REALES", None)  # nunca acciones reales en el equipo de desarrollo
    if esperar:
        return subprocess.run(args, cwd=RAIZ / "agent", env=entorno, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=kw.get("timeout", 600))
    return subprocess.Popen(args, cwd=RAIZ / "agent", env=entorno, stdout=kw.get("stdout", subprocess.DEVNULL),
                            stderr=kw.get("stderr", subprocess.STDOUT))


if __name__ == "__main__":
    print(sys.version)
