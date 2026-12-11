"""Pruebas de sistema de los requisitos no funcionales que se pueden verificar en el equipo de desarrollo.

ST-10 (RNF04) corte de conexión: el agente real sigue leyendo mientras la API está detenida y, al volver,
         entrega las lecturas guardadas con su marca de tiempo original, sin pérdidas ni duplicados.
         Escala de la prueba: lecturas cada 1 minuto y 6 minutos sin servidor (la ERS pide 2 horas con
         lecturas cada 5 minutos: 24 lecturas; aquí se esperan 6 por el mismo mecanismo).
ST-11 (RNF08) listado de equipos con 200 equipos enrolados: tiempo de respuesta de la API.
ST-12 (RNF01) HTTPS: el agente se enrola por TLS con el certificado de la organización, rechaza un servidor
         que no puede verificar, la API no acepta TLS < 1.2 y una captura del tráfico no contiene datos
         en texto plano; sin token, 401.
ST-13 (RF09) cada identificador del catálogo de aplicaciones aprobadas existe en winget (solo consulta).

Uso: python sistema/st_no_funcionales.py [ST-10 ST-11 ...]   (sin argumentos, todas)
"""
import os
import socket
import sqlite3
import ssl
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
from comun import ADMIN, CODIGO, PYTHON, RAIZ, agente, api, guardar_evidencia, sesion  # noqa: E402

import httpx  # noqa: E402

resultados: list[dict] = []


def registrar(id_prueba, requisitos, descripcion, aprobada, obtenido, observacion=""):
    resultados.append({"id": id_prueba, "requisitos": requisitos, "descripcion": descripcion,
                       "aprobada": bool(aprobada), "obtenido": obtenido, "observacion": observacion})
    print(f"{'APROBADA' if aprobada else 'FALLIDA '} {id_prueba} {descripcion}: {obtenido}", flush=True)


# ------------------------------------------------------------------------------------------------ ST-10
def st10_corte_de_conexion(minutos_corte: int = 6):
    carpeta = Path(tempfile.mkdtemp(prefix="st10_"))
    bd, datos = carpeta / "api.sqlite3", carpeta / "agente"
    registro = open(carpeta / "agente.log", "w", encoding="utf-8")
    puerto = 8041
    with api(puerto, bd) as (url, _, _):
        proc = agente(url, datos, "--intervalo", "1", "--sondeo", "20", "--sin-bandeja", esperar=False,
                      stdout=registro, stderr=subprocess.STDOUT)
        time.sleep(150)  # enrolamiento y dos lecturas con conexión
        corte = datetime.now(timezone.utc).replace(tzinfo=None)
    print(f"  API detenida a las {corte:%H:%M:%S} UTC; el agente sigue corriendo", flush=True)
    time.sleep(minutos_corte * 60)
    vuelta = datetime.now(timezone.utc).replace(tzinfo=None)
    with api(puerto, bd) as (url, _, _):
        print(f"  API de vuelta a las {vuelta:%H:%M:%S} UTC", flush=True)
        time.sleep(150)  # el agente vacía la cola en su próximo ciclo
        proc.terminate()
        proc.wait(20)
    registro.close()
    with sqlite3.connect(bd) as c:
        marcas = [datetime.fromisoformat(m) for (m,) in c.execute("SELECT marca_tiempo FROM lecturas ORDER BY marca_tiempo")]
        duplicadas = c.execute("SELECT COUNT(*) - COUNT(DISTINCT marca_tiempo) FROM lecturas").fetchone()[0]
    durante = [m for m in marcas if corte <= m < vuelta]
    huecos = [round((b - a).total_seconds()) for a, b in zip(marcas, marcas[1:])]
    esperadas = minutos_corte
    ok = len(durante) >= esperadas - 1 and duplicadas == 0 and max(huecos, default=0) <= 90
    registrar("ST-10", "RNF04, RF02", "Sin servidor, las lecturas se guardan y se entregan al volver, sin pérdidas ni duplicados",
              ok, f"{len(marcas)} lecturas en total; {len(durante)} con marca de tiempo dentro del corte de "
                  f"{minutos_corte} min (se esperaban {esperadas}); duplicadas: {duplicadas}; mayor separación entre "
                  f"lecturas consecutivas: {max(huecos, default=0)} s",
              "Escala reducida: 1 lectura/min y 6 min de corte; la ERS pide 2 h con lecturas cada 5 min.")
    return {"corte_utc": corte, "vuelta_utc": vuelta, "marcas": marcas, "separaciones_s": huecos}


# ------------------------------------------------------------------------------------------------ ST-11
def st11_listado_200_equipos():
    carpeta = Path(tempfile.mkdtemp(prefix="st11_"))
    bd = carpeta / "rnf08.sqlite3"
    env = {**os.environ, "SENTINELA_BD_URL": f"sqlite:///{bd.as_posix()}", "SENTINELA_ADMIN_CORREO": ADMIN[0],
           "SENTINELA_ADMIN_CLAVE": ADMIN[1]}
    subprocess.run([str(PYTHON), "-m", "scripts.sembrar_demo", "--reiniciar", "--equipos", "200"], cwd=RAIZ / "backend",
                   env=env, check=True, capture_output=True)
    with api(8042, bd) as (url, _, _):
        s = sesion(url)
        s.get("/equipos", params={"tamano": 25})  # calentamiento
        tiempos = {}
        for nombre, params in {"primera página (25, como el panel)": {"tamano": 25},
                               "filtro Crítico": {"tamano": 25, "estado": "Critico"},
                               "búsqueda por texto": {"tamano": 25, "texto": "PC-ADM"},
                               "última página (8 de 8)": {"tamano": 25, "pagina": 8},
                               "página máxima (100 equipos)": {"tamano": 100}}.items():
            ms = []
            for _ in range(20):
                t = time.perf_counter()
                r = s.get("/equipos", params=params)
                ms.append((time.perf_counter() - t) * 1000)
                assert r.status_code == 200, (params, r.status_code, r.text[:200])
            tiempos[nombre] = {"mediana_ms": round(statistics.median(ms)), "maximo_ms": round(max(ms)),
                               "total": r.json()["total"]}
    peor = max(v["maximo_ms"] for v in tiempos.values())
    registrar("ST-11", "RNF08, RF05", "El listado de equipos responde en 3 s o menos con 200 equipos",
              peor <= 3000 and tiempos["primera página (25, como el panel)"]["total"] == 200,
              f"{tiempos['primera página (25, como el panel)']['total']} equipos; " + "; ".join(
                  f"{k}: mediana {v['mediana_ms']} ms, máximo {v['maximo_ms']} ms" for k, v in tiempos.items()),
              "Tiempo de la API medido desde el cliente (20 repeticiones). La carga en el navegador se mide aparte.")
    return {"base": str(bd), "tiempos": tiempos}


# ------------------------------------------------------------------------------------------------ ST-12
def certificado(carpeta: Path) -> tuple[Path, Path]:
    cert, clave = carpeta / "servidor.pem", carpeta / "servidor.key"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-keyout", str(clave),
                    "-out", str(cert), "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1"],
                   check=True, capture_output=True)
    return cert, clave


class Retransmisor(threading.Thread):
    """Proxy TCP entre el agente y la API que guarda todo lo que pasa por la red (la «captura de tráfico»)."""

    def __init__(self, puerto_local: int, puerto_destino: int):
        super().__init__(daemon=True)
        self.capturado = bytearray()
        self.oyente = socket.create_server(("127.0.0.1", puerto_local))
        self.destino = puerto_destino

    def run(self):
        while True:
            try:
                cliente, _ = self.oyente.accept()
            except OSError:
                return
            servidor = socket.create_connection(("127.0.0.1", self.destino))
            for a, b in ((cliente, servidor), (servidor, cliente)):
                threading.Thread(target=self._copiar, args=(a, b), daemon=True).start()

    def _copiar(self, origen, destino):
        try:
            while datos := origen.recv(65536):
                self.capturado += datos
                destino.sendall(datos)
        except OSError:
            pass
        finally:
            for s in (origen, destino):
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def cerrar(self):
        self.oyente.close()


def version_tls(puerto: int, maxima: ssl.TLSVersion | None = None) -> str:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    ctx.minimum_version = ssl.TLSVersion.MINIMUM_SUPPORTED
    if maxima:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)  # TLS 1.1 está obsoleto: justamente se prueba que se rechace
            ctx.maximum_version = maxima
    try:
        with socket.create_connection(("127.0.0.1", puerto), timeout=5) as s, ctx.wrap_socket(s) as t:
            return t.version()
    except (ssl.SSLError, OSError) as e:
        return f"rechazada ({type(e).__name__})"


def st12_https():
    carpeta = Path(tempfile.mkdtemp(prefix="st12_"))
    cert, clave = certificado(carpeta)
    with api(8443, ssl=(cert, clave)) as (url, _, _):
        # 1. sin el certificado de la organización, el agente no confía en el servidor y no se enrola
        sin_cert = agente(url, carpeta / "agente_sin_cert", "--una-vez", "--sin-bandeja", timeout=120)
        enrolado_sin_cert = (carpeta / "agente_sin_cert" / "token_agente.dat").exists()
        # 2. con el certificado, a través del retransmisor que captura el tráfico
        rt = Retransmisor(8444, 8443)
        rt.start()
        con_cert = agente("https://127.0.0.1:8444", carpeta / "agente", "--una-vez", "--sin-bandeja",
                          env={"SENTINELA_CERTIFICADO_SERVIDOR": str(cert)}, timeout=300)
        time.sleep(1)
        rt.cerrar()
        s = sesion(url)
        equipos = s.get("/equipos").json()["items"]
        nombre = equipos[0]["nombre"] if equipos else os.environ.get("COMPUTERNAME", "")
        detalle = s.get(f"/equipos/{equipos[0]['idEquipo']}").json() if equipos else {}
        apps = [a["nombre"] for a in (detalle.get("inventario") or {}).get("aplicaciones", [])][:20]
        captura = bytes(rt.capturado)
        en_claro = [t for t in [nombre, CODIGO, "usoCpu", "aplicaciones", "Authorization", *apps]
                    if t and t.encode("utf-8") in captura]
        # 3. versiones de TLS que acepta la API
        negociada = version_tls(8443)
        tls11 = version_tls(8443, ssl.TLSVersion.TLSv1_1)
        # 4. HTTP sin cifrar y peticiones sin token
        try:
            httpx.get("http://127.0.0.1:8443/api/salud", timeout=3)
            http_claro = "respondió"
        except httpx.HTTPError as e:
            http_claro = f"rechazado ({type(e).__name__})"
        sin_token = httpx.post(f"{url}/api/agente/lecturas", json={"campo": "inválido"}, verify=False).status_code
        token_falso = httpx.get(f"{url}/api/agente/comandos/pendientes", headers={"Authorization": "Bearer falso"}, verify=False).status_code
    registrar("ST-12a", "RNF01, RF01", "El agente se enrola por HTTPS con el certificado de la organización",
              equipos and con_cert.returncode == 0, f"{len(equipos)} equipo(s) enrolado(s) por HTTPS; {len(captura)} bytes capturados")
    registrar("ST-12b", "RNF01", "Sin el certificado, el agente no confía en el servidor y no envía datos",
              not enrolado_sin_cert and "CERTIFICATE_VERIFY_FAILED" in (sin_cert.stdout + sin_cert.stderr),
              f"enrolado sin certificado: {enrolado_sin_cert}; error de verificación en el registro: "
              f"{'CERTIFICATE_VERIFY_FAILED' in (sin_cert.stdout + sin_cert.stderr)}")
    registrar("ST-12c", "RNF01", "La API solo acepta TLS 1.2 o superior",
              negociada in ("TLSv1.2", "TLSv1.3") and tls11.startswith("rechazada"),
              f"versión negociada: {negociada}; cliente limitado a TLS 1.1: {tls11}; HTTP sin cifrar: {http_claro}")
    registrar("ST-12d", "RNF01, RNF05", "Una captura del tráfico no muestra datos en texto plano",
              len(captura) > 10000 and not en_claro,
              f"se buscaron {2 + 3 + len(apps)} textos conocidos (nombre del equipo, código de enrolamiento, campos JSON, "
              f"cabecera de autorización y {len(apps)} aplicaciones) en {len(captura)} bytes: encontrados {en_claro or 'ninguno'}")
    registrar("ST-12e", "RNF01", "Sin token o con un token inválido, la API responde 401",
              sin_token == 401 and token_falso == 401, f"sin token: {sin_token}; token inválido: {token_falso}")
    return {"bytes_capturados": len(captura), "tls": negociada, "tls11": tls11}


# ------------------------------------------------------------------------------------------------ ST-13
def st13_catalogo_winget():
    sys.path.insert(0, str(RAIZ / "backend"))
    from app.dominio.acciones import CATALOGO_INICIAL
    filas = {}
    for app in CATALOGO_INICIAL:
        ident, nombre = app[1], app[0]
        r = subprocess.run(["winget", "show", "--id", ident, "--exact", "--accept-source-agreements",
                            "--disable-interactivity"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
        version = next((l.split(":", 1)[1].strip() for l in r.stdout.splitlines()
                        if l.strip().lower().startswith(("version:", "versión:"))), None)
        filas[nombre] = {"id": ident, "existe": r.returncode == 0, "version": version}
    registrar("ST-13", "RF09", "Cada aplicación del catálogo aprobado existe en el repositorio de winget",
              all(f["existe"] for f in filas.values()),
              "; ".join(f"{n} ({f['id']}): {'v' + f['version'] if f['existe'] and f['version'] else ('existe' if f['existe'] else 'NO EXISTE')}"
                        for n, f in filas.items()),
              "Solo consulta (winget show); la instalación real se prueba en la VM (limitación declarada).")
    return filas


PRUEBAS = {"ST-10": st10_corte_de_conexion, "ST-11": st11_listado_200_equipos, "ST-12": st12_https,
           "ST-13": st13_catalogo_winget}

if __name__ == "__main__":
    elegidas = sys.argv[1:] or list(PRUEBAS)
    detalle = {}
    for nombre in elegidas:
        try:
            detalle[nombre] = PRUEBAS[nombre]()
        except Exception as e:  # una prueba que no termina queda registrada como fallida
            registrar(nombre, "", "La prueba no pudo completarse", False, repr(e))
    for nombre in elegidas:
        guardar_evidencia(f"{nombre.lower().replace('-', '')}_no_funcional",
                          {"resultados": [r for r in resultados if r["id"].startswith(nombre)],
                           "detalle": detalle.get(nombre)})
    print(f"{sum(r['aprobada'] for r in resultados)}/{len(resultados)} aprobadas")
