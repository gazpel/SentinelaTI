"""Pruebas de sistema ST-01 a ST-08: el flujo completo con procesos reales en el equipo de desarrollo.

La API corre con uvicorn y el agente real (``python -m sentinela_agente --una-vez``) se ejecuta como
lo haría el servicio en cada ciclo: se enrola con los datos reales del equipo, envía su lectura, su
inventario y el estado de Windows Update, y ejecuta las órdenes pendientes en modo seguro. La ventana
del aviso (W3) aparece de verdad en el escritorio y se opera desde otro proceso (ventana_w3.py).

Uso: python sistema/st_flujo_completo.py
"""
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
import threading
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
import ventana_w3 as w3  # noqa: E402
from comun import EVIDENCIA, RAIZ, agente, api, crear_tecnico, guardar_evidencia, sesion  # noqa: E402
from sentinela_agente.recolectores import RecolectorActualizaciones  # noqa: E402

AVISO = 10  # segundos de cuenta regresiva en las pruebas (5 min en producción)
POSPOSICION = 8  # segundos (30 min en producción)
resultados: list[dict] = []


def registrar(id_prueba, requisitos, descripcion, aprobada, obtenido, observacion=""):
    resultados.append({"id": id_prueba, "requisitos": requisitos, "descripcion": descripcion,
                       "aprobada": bool(aprobada), "obtenido": obtenido, "observacion": observacion})
    print(f"{'APROBADA' if aprobada else 'FALLIDA '} {id_prueba} {descripcion}: {obtenido}")


def fecha(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")) if iso else None


def ordenar(cliente, id_equipo, **cuerpo):
    r = cliente.post(f"/equipos/{id_equipo}/comandos", json=cuerpo)
    return r


def correr_agente(url, datos, operar_ventana=None):
    """Ejecuta un ciclo del agente; si se indica, opera la ventana W3 en paralelo."""
    hilo = threading.Thread(target=operar_ventana, daemon=True) if operar_ventana else None
    if hilo:
        hilo.start()
    r = agente(url, datos, "--una-vez", "--aviso", str(AVISO), "--posposicion", str(POSPOSICION))
    if hilo:
        hilo.join(120)
    return r


def oraculo_aplicaciones() -> int:
    salida = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                             str(RAIZ / "agent" / "tests" / "oraculo_aplicaciones.ps1")],
                            capture_output=True, text=True, encoding="utf-8").stdout
    return len({l.strip().lower() for l in salida.splitlines() if l.strip()})


def main():
    datos = Path(tempfile.mkdtemp(prefix="agente_sistema_"))
    with api(8031) as (url, _, carpeta_api):
        admin = sesion(url)
        tec = crear_tecnico(admin, url)

        # ------------------------------------------------------------ ST-01 enrolamiento y primer reporte
        inicio = time.monotonic()
        r = correr_agente(url, datos)
        segundos = round(time.monotonic() - inicio, 1)
        listado = tec.get("/equipos").json()
        equipo = listado["items"][0] if listado["items"] else None
        registrar("ST-01a", "RF01", "El equipo real aparece en el listado antes de 5 minutos",
                  equipo is not None and segundos < 300, f"{listado['total']} equipo(s) en {segundos} s",
                  "" if r.returncode == 0 else r.stdout[-400:])
        id_e = equipo["idEquipo"]
        detalle = tec.get(f"/equipos/{id_e}").json()
        l = detalle["ultimaLectura"]
        campos = all(l.get(k) is not None for k in ("usoCpu", "usoRam", "horasEncendido")) and l["discos"]
        registrar("ST-01b", "RF02", "La lectura del equipo real trae los 5 campos (temperatura nula = no disponible)",
                  campos, f"CPU {l['usoCpu']} %, RAM {l['usoRam']} %, {len(l['discos'])} disco(s), "
                          f"temperatura {l['temperaturaCpu'] if l['temperaturaCpu'] is not None else 'no disponible'}")
        apps = len(detalle["inventario"]["aplicaciones"]) if detalle["inventario"] else 0
        esperado = oraculo_aplicaciones()
        registrar("ST-01c", "RF03", "El inventario coincide con «Aplicaciones instaladas» de Windows",
                  apps == esperado and apps > 0, f"{apps} aplicaciones en el servidor; Windows lista {esperado}")
        so = detalle["estadoActualizacionSo"]
        referencia = RecolectorActualizaciones().leer_estado()
        coincide = (so and so["pendientes"] == referencia.pendientes and
                    (fecha(so["fechaUltimaInstalada"]) == referencia.fecha_ultima_instalada))
        registrar("ST-01d", "RF04", "Pendientes y última actualización coinciden con Windows Update",
                  coincide, f"servidor: {so and so['pendientes']} pendientes, última {so and so['fechaUltimaInstalada']}; "
                            f"Windows Update: {referencia.pendientes}, {referencia.fecha_ultima_instalada}")

        # ------------------------------------------------------------ ST-02 reinicio con posposición (RF08, RF15)
        id_c = ordenar(tec, id_e, tipo="ReiniciarApagar", modo="Reiniciar").json()["idComando"]
        capturas = {}

        def posponer_y_esperar():
            h = w3.esperar_ventana()
            if not h:
                return
            capturas["aparicion"] = time.monotonic()
            capturas["primero"] = w3.capturar(h, EVIDENCIA / "w3_aviso_reinicio.png")
            capturas["botones_1"] = {t: e for t, (_, e) in w3.botones(h).items()}
            w3.pulsar(h, "Posponer")
            capturas["cerro_al_posponer"] = w3.esperar_cierre(h, 5)
            t = time.monotonic()
            h2 = w3.esperar_ventana(POSPOSICION + 30)
            if h2:
                capturas["reaparecio_tras_s"] = round(time.monotonic() - t, 1)
                capturas["segundo"] = w3.capturar(h2, EVIDENCIA / "w3_aviso_tras_posponer.png")
                capturas["botones_2"] = {t: e for t, (_, e) in w3.botones(h2).items()}
                w3.pulsar(h2, "Ya se pospuso")  # deshabilitado: el clic no debe cerrar la ventana
                capturas["segundo_posponer_ignorado"] = not w3.esperar_cierre(h2, 1.5)
                w3.esperar_cierre(h2, AVISO + 20)  # nadie responde: termina la cuenta regresiva
                capturas["en_aviso_s"] = time.monotonic() - capturas["aparicion"]

        correr_agente(url, datos, posponer_y_esperar)
        c = tec.get(f"/comandos/{id_c}").json()
        espera = (fecha(c["fechaResultado"]) - fecha(c["fechaEntrega"])).total_seconds() if c["fechaResultado"] else None
        # tiempo atribuible al sistema: entrega→resultado menos lo que duró el aviso con su posposición
        neto = None if espera is None or "en_aviso_s" not in capturas else round(espera - capturas["en_aviso_s"], 1)
        registrar("ST-02a", "RF15", "Aviso W3 con cuenta regresiva y «Posponer» una sola vez",
                  capturas.get("botones_1", {}).get("Posponer 30 minutos") is True
                  and capturas.get("botones_2", {}).get("Ya se pospuso una vez") is False
                  and capturas.get("cerro_al_posponer") and capturas.get("segundo_posponer_ignorado")
                  and c["desenlaceAviso"] == "Pospuesto",
                  f"botones del 1.er aviso: {capturas.get('botones_1')}; «Posponer» lo cerró: "
                  f"{capturas.get('cerro_al_posponer')}; botones del 2.º: {capturas.get('botones_2')}; el aviso reapareció a los "
                  f"{capturas.get('reaparecio_tras_s')} s (posposición de prueba: {POSPOSICION} s); un 2.º «Posponer» "
                  f"fue ignorado: {capturas.get('segundo_posponer_ignorado')}; desenlace registrado: {c['desenlaceAviso']}")
        registrar("ST-02b", "RF08, RF14", "El reinicio se ejecuta (modo seguro) dentro de 2 min, descontando el aviso",
                  c["estado"] == "Ejecutado" and neto is not None and neto <= 120,
                  f"estado {c['estado']}; entrega→resultado {round(espera, 1) if espera else None} s, de ellos "
                  f"{round(capturas.get('en_aviso_s', 0), 1)} s de aviso y posposición; neto {neto} s",
                  "Modo seguro: shutdown.exe no se invoca en el equipo de desarrollo (salvaguarda del L1).")

        # ------------------------------------------------------------ ST-03 ejecutar ahora (RF15)
        id_c = ordenar(tec, id_e, tipo="ReiniciarApagar", modo="Apagar").json()["idComando"]

        def ejecutar_ahora():
            h = w3.esperar_ventana()
            if h:
                w3.pulsar(h, "Ejecutar ahora")

        t0 = time.monotonic()
        correr_agente(url, datos, ejecutar_ahora)
        c = tec.get(f"/comandos/{id_c}").json()
        registrar("ST-03", "RF15, RF08", "«Ejecutar ahora» no espera la cuenta regresiva",
                  c["estado"] == "Ejecutado" and c["desenlaceAviso"] == "EjecutarAhora",
                  f"estado {c['estado']}, desenlace {c['desenlaceAviso']}, ciclo del agente {round(time.monotonic() - t0, 1)} s")

        # ------------------------------------------------------------ ST-04 instalación desde el catálogo (RF09)
        antes = tec.get(f"/equipos/{id_e}").json()["inventario"]["fechaReporte"]
        siete_zip = next(a for a in tec.get("/catalogo").json() if a["nombre"] == "7-Zip")
        fuera = ordenar(tec, id_e, tipo="InstalarApp", idAplicacion="aplicacion-no-aprobada")
        id_c = ordenar(tec, id_e, tipo="InstalarApp", idAplicacion=siete_zip["idAplicacion"]).json()["idComando"]
        r = correr_agente(url, datos)
        c = tec.get(f"/comandos/{id_c}").json()
        despues = tec.get(f"/equipos/{id_e}").json()["inventario"]["fechaReporte"]
        registrar("ST-04", "RF09, RF03", "Instalación desde el catálogo; una aplicación fuera de él se rechaza",
                  fuera.status_code == 422 and c["estado"] == "Ejecutado" and despues > antes and "winget install --id 7zip.7zip" in r.stderr + r.stdout,
                  f"fuera del catálogo → {fuera.status_code}; orden {c['estado']} ({c['motivoFallo'] or 'sin error'}); "
                  f"inventario reenviado: {despues > antes}",
                  "Modo seguro: el agente registra el comando winget sin ejecutarlo; que la aplicación aparezca en el "
                  "inventario se verificó en integración (IT-04) y queda pendiente en una VM.")

        # ------------------------------------------------------------ ST-05 actualización del SO simulada (RF10)
        id_c = ordenar(tec, id_e, tipo="ActualizarSO").json()["idComando"]
        visto = {}

        def solo_mirar():
            h = w3.esperar_ventana()
            if h:
                visto["captura"] = w3.capturar(h, EVIDENCIA / "w3_aviso_actualizacion.png")
                w3.esperar_cierre(h, AVISO + 20)

        estados = [tec.get(f"/comandos/{id_c}").json()["estado"]]
        correr_agente(url, datos, solo_mirar)
        c = tec.get(f"/comandos/{id_c}").json()
        estados += [c["estado"]]
        registrar("ST-05", "RF10, RF15", "Actualización simulada: Pendiente → Entregado → Ejecutado, con aviso",
                  estados == ["Pendiente", "Ejecutado"] and c["fechaEntrega"] and c["simulado"] and c["desenlaceAviso"] == "CuentaTerminada",
                  f"estados {estados}, entregada {c['fechaEntrega']}, simulada {c['simulado']}, aviso {c['desenlaceAviso']}")

        # ------------------------------------------------------------ ST-06 escritorio remoto simulado (RF12)
        id_c = ordenar(tec, id_e, tipo="EscritorioRemoto").json()["idComando"]
        correr_agente(url, datos)
        activa = tec.get(f"/comandos/{id_c}").json()["sesionActiva"]
        time.sleep(2)
        c = tec.post(f"/comandos/{id_c}/terminar-sesion").json()
        registrar("ST-06", "RF12", "Sesión remota simulada: el equipo la acepta y el técnico la termina",
                  activa and c["estado"] == "Ejecutado" and c["inicioSesion"] < c["fechaResultado"],
                  f"sesión activa tras el sondeo: {activa}; inicio {c['inicioSesion']}, fin {c['fechaResultado']}")

        # ------------------------------------------------------------ ST-07 formateo y control de acceso (RF11, RNF07)
        nombre = tec.get(f"/equipos/{id_e}").json()["nombre"]
        r_tec = ordenar(tec, id_e, tipo="Formatear", nombreConfirmado=nombre)
        r_mal = ordenar(admin, id_e, tipo="Formatear", nombreConfirmado=nombre.lower())
        id_c = ordenar(admin, id_e, tipo="Formatear", nombreConfirmado=nombre).json()["idComando"]

        def ejecutar_ya():
            h = w3.esperar_ventana()
            if h:
                w3.pulsar(h, "Ejecutar ahora")

        correr_agente(url, datos, ejecutar_ya)
        c = admin.get(f"/comandos/{id_c}").json()
        sin_permiso = [tec.get("/usuarios").status_code, tec.put("/umbrales/CPU", json={"advertencia": 70, "critico": 90}).status_code]
        registrar("ST-07", "RF11, RNF07", "Formateo solo con rol Administrador y nombre exacto; funciones exclusivas → 403",
                  r_tec.status_code == 403 and r_mal.status_code == 422 and c["estado"] == "Ejecutado" and c["simulado"]
                  and sin_permiso == [403, 403],
                  f"Técnico → {r_tec.status_code}; nombre en minúsculas → {r_mal.status_code}; Administrador → {c['estado']} "
                  f"(simulado); Técnico en usuarios/umbrales → {sin_permiso}")

        # ------------------------------------------------------------ ST-08 bitácora (RF14, RF18, RNF12)
        entradas = admin.get("/bitacora").json()
        ordenes = admin.get("/comandos").json()
        por_comando = len(entradas) - sum(e["estadoResultante"] == "Denegado" for e in entradas)
        completas = all(e["cerrada"] and e["fechaResultado"] and e["nombreUsuario"] and e["nombreEquipo"] for e in entradas)
        rutas = subprocess.run([sys.executable, "-c", "import httpx,sys; print(httpx.get(sys.argv[1]).text)", f"{url}/openapi.json"],
                               capture_output=True, text=True).stdout
        import json
        contrato = json.loads(rutas)["paths"]
        metodos = sorted({m.upper() for ruta, ops in contrato.items() if "bitacora" in ruta for m in ops})
        filtrada = admin.get("/bitacora", params={"tipo": "InstalarApp"}).json()
        registrar("ST-08", "RF14, RF18, RNF12", "Una entrada completa por orden; filtros; la API no permite editar ni borrar",
                  por_comando == len(ordenes) and completas and metodos == ["GET"] and len(filtrada) == 1,
                  f"{len(ordenes)} órdenes → {por_comando} entradas (+{len(entradas) - por_comando} intento denegado); "
                  f"todas cerradas y completas: {completas}; métodos sobre /bitacora: {metodos}; filtro InstalarApp → {len(filtrada)}")

    aprobadas = sum(r["aprobada"] for r in resultados)
    print(guardar_evidencia("st01_st08_flujo_completo", {"aprobadas": aprobadas, "total": len(resultados),
                                                          "resultados": resultados}))
    print(f"{aprobadas}/{len(resultados)} aprobadas")


if __name__ == "__main__":
    main()
