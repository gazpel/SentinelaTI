"""RF03 (inventario) y RF04 (actualizaciones del SO). Casos CP-34 a CP-38 (L6)."""
from datetime import datetime, timedelta, timezone

import pytest

from conftest import enrolar


def inventario(apps=None, hace=timedelta(0), **extra) -> dict:
    marca = datetime.now(timezone.utc) - hace
    cuerpo = {"marcaTiempo": marca.isoformat(), "modelo": "OptiPlex 7090", "sistemaOperativo": "Windows 11 Pro",
              "direccionIp": "10.0.0.99", "ultimoUsuario": "mperez",
              "aplicaciones": apps if apps is not None else [
                  {"nombre": "7-Zip 24.08 (x64)", "version": "24.08", "editor": "Igor Pavlov"},
                  {"nombre": "Google Chrome", "version": "131.0.6778.86", "editor": "Google LLC"}]}
    cuerpo.update(extra)
    return cuerpo


def estado_so(pendientes=3, ultima_hace=timedelta(days=4), hace=timedelta(0), **extra) -> dict:
    ahora = datetime.now(timezone.utc)
    cuerpo = {"marcaTiempo": (ahora - hace).isoformat(), "pendientes": pendientes,
              "fechaUltimaInstalada": None if ultima_hace is None else (ahora - ultima_hace).isoformat()}
    cuerpo.update(extra)
    return cuerpo


def detalle(cliente, h, id_equipo) -> dict:
    r = cliente.get(f"/api/panel/equipos/{id_equipo}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_cp34_inventario_se_registra_y_se_muestra_en_el_detalle(cliente, h_tecnico):
    id_equipo, h_ag = enrolar(cliente, ip="10.0.0.1", usuario="usuario1")
    assert detalle(cliente, h_tecnico, id_equipo)["inventario"] is None  # antes del primer reporte
    assert cliente.post("/api/agente/inventario", headers=h_ag, json=inventario()).status_code == 204
    d = detalle(cliente, h_tecnico, id_equipo)
    assert [a["nombre"] for a in d["inventario"]["aplicaciones"]] == ["7-Zip 24.08 (x64)", "Google Chrome"]
    assert d["inventario"]["aplicaciones"][0] == {"nombre": "7-Zip 24.08 (x64)", "version": "24.08", "editor": "Igor Pavlov"}
    # Los datos de identificación del inventario actualizan la ficha y el listado (RF03, RF05).
    assert (d["modelo"], d["direccionIp"], d["ultimoUsuario"]) == ("OptiPlex 7090", "10.0.0.99", "mperez")


def test_cp35_inventario_nuevo_reemplaza_y_uno_atrasado_no(cliente, h_tecnico):
    id_equipo, h_ag = enrolar(cliente)
    cliente.post("/api/agente/inventario", headers=h_ag, json=inventario(hace=timedelta(hours=1)))
    cliente.post("/api/agente/inventario", headers=h_ag,
                 json=inventario(apps=[{"nombre": "VLC media player", "version": "3.0.21", "editor": "VideoLAN"}]))
    assert [a["nombre"] for a in detalle(cliente, h_tecnico, id_equipo)["inventario"]["aplicaciones"]] == ["VLC media player"]
    # Un inventario más antiguo que el vigente (p. ej. reenviado tarde) no lo reemplaza.
    cliente.post("/api/agente/inventario", headers=h_ag, json=inventario(hace=timedelta(hours=2)))
    assert [a["nombre"] for a in detalle(cliente, h_tecnico, id_equipo)["inventario"]["aplicaciones"]] == ["VLC media player"]


@pytest.mark.parametrize("cuerpo, esperado", [
    (inventario(navegacion=["https://ejemplo.cl"]), 422),          # campo fuera del contrato (RNF05)
    (inventario(apps=[{"nombre": "", "version": "1"}]), 422),      # aplicación sin nombre
    (inventario(apps=[{"nombre": "X", "ruta": "C:/x"}]), 422),     # campo extra en una aplicación
    (inventario(apps=[{"nombre": f"App {i}"} for i in range(2001)]), 422),  # sobre el máximo
    (inventario(apps=[{"nombre": f"App {i}"} for i in range(2000)]), 204),  # justo en el máximo
    (inventario(apps=[]), 204),                                     # equipo sin aplicaciones: válido
    (inventario(hace=-timedelta(minutes=10)), 422),                 # marca en el futuro
])
def test_cp36_validacion_del_inventario(cliente, cuerpo, esperado):
    _, h_ag = enrolar(cliente)
    assert cliente.post("/api/agente/inventario", headers=h_ag, json=cuerpo).status_code == esperado


def test_cp36b_inventario_sin_token_es_rechazado(cliente):
    assert cliente.post("/api/agente/inventario", json=inventario()).status_code == 401


def test_cp37_estado_de_actualizaciones_se_registra(cliente, h_tecnico):
    id_equipo, h_ag = enrolar(cliente)
    assert detalle(cliente, h_tecnico, id_equipo)["estadoActualizacionSo"] is None
    assert cliente.post("/api/agente/estado-so", headers=h_ag, json=estado_so(pendientes=3)).status_code == 204
    e = detalle(cliente, h_tecnico, id_equipo)["estadoActualizacionSo"]
    assert e["pendientes"] == 3 and e["fechaUltimaInstalada"].endswith("Z")
    # Windows Update no respondió: se guarda como «no disponible», no como 0 (igual que la temperatura en RF02).
    cliente.post("/api/agente/estado-so", headers=h_ag, json=estado_so(pendientes=None, ultima_hace=None))
    e = detalle(cliente, h_tecnico, id_equipo)["estadoActualizacionSo"]
    assert e["pendientes"] is None and e["fechaUltimaInstalada"] is None


@pytest.mark.parametrize("pendientes, esperado", [(-1, 422), (0, 204), (1000, 204), (1001, 422), ("3", 204), (2.5, 422)])
def test_cp38_particiones_de_la_cantidad_de_pendientes(cliente, pendientes, esperado):
    _, h_ag = enrolar(cliente)
    assert cliente.post("/api/agente/estado-so", headers=h_ag, json=estado_so(pendientes=pendientes)).status_code == esperado


def test_cp38b_fechas_futuras_y_campos_extra_se_rechazan(cliente):
    _, h_ag = enrolar(cliente)
    assert cliente.post("/api/agente/estado-so", headers=h_ag, json=estado_so(ultima_hace=-timedelta(days=1))).status_code == 422
    assert cliente.post("/api/agente/estado-so", headers=h_ag, json=estado_so(hace=-timedelta(minutes=10))).status_code == 422
    assert cliente.post("/api/agente/estado-so", headers=h_ag, json=estado_so(kb=["KB5044284"])).status_code == 422


@pytest.mark.parametrize("metodo, ruta", [
    ("post", "/api/agente/lecturas"), ("post", "/api/agente/inventario"), ("post", "/api/agente/estado-so"),
    ("post", "/api/agente/comandos/c-1/resultado"), ("get", "/api/agente/comandos/pendientes")])
@pytest.mark.parametrize("cabecera", [{}, {"Authorization": "Bearer token-falso"}, {"Authorization": "Basic abc"}])
def test_cp56_sin_token_valido_es_401_antes_de_validar_el_cuerpo(cliente, metodo, ruta, cabecera):
    """RNF01, regresión de DEF-05: con un cuerpo inválido y sin token válido, la API respondía 422
    (describiendo el formato esperado) en lugar de 401."""
    kw = {"json": {"campo": "inválido"}} if metodo == "post" else {}
    assert getattr(cliente, metodo)(ruta, headers=cabecera, **kw).status_code == 401
