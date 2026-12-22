"""RF09 (instalación desde el catálogo), RF10 (actualización del SO simulada), RF12 (escritorio remoto
simulado) y RF15 (registro del aviso al usuario final). Casos CP-39 a CP-46 (L6)."""
from datetime import timedelta

import pytest

from app.dominio.acciones import AplicacionAprobada
from app.dominio.base import ahora
from conftest import enrolar
from test_rf03_rf04_inventario import inventario
from test_rf08_rf11_rf14_rf18_acciones import bitacora, informar, ordenar, pendientes


def catalogo(cliente, h) -> list[dict]:
    r = cliente.get("/api/panel/catalogo", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def app_del_catalogo(cliente, h, nombre="7-Zip") -> dict:
    return next(a for a in catalogo(cliente, h) if a["nombre"] == nombre)


def comando(cliente, h, id_comando) -> dict:
    r = cliente.get(f"/api/panel/comandos/{id_comando}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ RF09
def test_cp39_instalacion_de_una_aplicacion_del_catalogo(cliente, h_tecnico):
    nombres = [a["nombre"] for a in catalogo(cliente, h_tecnico)]
    assert len(nombres) == 8 and nombres == sorted(nombres, key=str.lower)
    id_equipo, h_ag = enrolar(cliente)
    app = app_del_catalogo(cliente, h_tecnico)
    r = ordenar(cliente, h_tecnico, id_equipo, tipo="InstalarApp", idAplicacion=app["idAplicacion"])
    assert r.status_code == 201 and r.json()["descripcion"] == "Instalación de 7-Zip" and r.json()["simulado"] is False
    [orden] = pendientes(cliente, h_ag)
    # CU07 1b: instalación silenciosa, sin aviso al usuario; el agente recibe el identificador de winget.
    assert orden["parametros"] == {"identificadorWinget": "7zip.7zip", "nombre": "7-Zip"}
    assert orden["interrumpeUso"] is False


@pytest.mark.parametrize("id_aplicacion", [None, "no-existe", "inactiva"])
def test_cp40_aplicacion_fuera_del_catalogo_no_se_puede_ordenar(cliente, contenedor, h_tecnico, id_aplicacion):
    if id_aplicacion == "inactiva":  # una aplicación retirada del catálogo
        a = AplicacionAprobada(nombre="Programa retirado", identificador_winget="Retirado.App", activa=False)
        contenedor.catalogo.guardar(a)
        contenedor.bd.commit()
        id_aplicacion = a.id_aplicacion
        assert "Programa retirado" not in [x["nombre"] for x in catalogo(cliente, h_tecnico)]
    id_equipo, h_ag = enrolar(cliente)
    r = ordenar(cliente, h_tecnico, id_equipo, tipo="InstalarApp", idAplicacion=id_aplicacion)
    assert r.status_code == 422
    assert pendientes(cliente, h_ag) == [] and bitacora(cliente, h_tecnico) == []


def test_cp41_la_aplicacion_instalada_aparece_en_el_inventario(cliente, h_tecnico):
    """Criterio de aceptación de RF09 en la API: tras Ejecutado, el agente envía el inventario actualizado."""
    id_equipo, h_ag = enrolar(cliente)
    app = app_del_catalogo(cliente, h_tecnico, "VLC media player")
    id_c = ordenar(cliente, h_tecnico, id_equipo, tipo="InstalarApp", idAplicacion=app["idAplicacion"]).json()["idComando"]
    pendientes(cliente, h_ag)
    assert informar(cliente, h_ag, id_c).status_code == 204
    cliente.post("/api/agente/inventario", headers=h_ag,
                 json=inventario(apps=[{"nombre": "VLC media player", "version": "3.0.21", "editor": "VideoLAN"}]))
    d = cliente.get(f"/api/panel/equipos/{id_equipo}", headers=h_tecnico).json()
    assert "VLC media player" in [a["nombre"] for a in d["inventario"]["aplicaciones"]]
    [entrada] = bitacora(cliente, h_tecnico)
    assert (entrada["descripcion"], entrada["estadoResultante"]) == ("Instalación de VLC media player", "Ejecutado")


def test_cp41b_instalacion_fallida_registra_el_motivo(cliente, h_tecnico):
    id_equipo, h_ag = enrolar(cliente)
    app = app_del_catalogo(cliente, h_tecnico)
    id_c = ordenar(cliente, h_tecnico, id_equipo, tipo="InstalarApp", idAplicacion=app["idAplicacion"]).json()["idComando"]
    pendientes(cliente, h_ag)
    informar(cliente, h_ag, id_c, exito=False, mensaje="winget: código 0x8A150014 (sin conexión)")
    assert comando(cliente, h_tecnico, id_c)["motivoFallo"].startswith("winget")
    assert bitacora(cliente, h_tecnico)[0]["estadoResultante"] == "Fallido"


# ------------------------------------------------------------------ RF10
def test_cp42_actualizacion_del_so_simulada_recorre_el_ciclo(cliente, h_tecnico):
    id_equipo, h_ag = enrolar(cliente)
    r = ordenar(cliente, h_tecnico, id_equipo, tipo="ActualizarSO")
    assert r.status_code == 201 and r.json()["estado"] == "Pendiente" and r.json()["simulado"] is True
    [orden] = pendientes(cliente, h_ag)
    assert orden["interrumpeUso"] is True and orden["simulado"] is True  # RF15 exige aviso
    assert comando(cliente, h_tecnico, orden["idComando"])["estado"] == "Entregado"
    informar(cliente, h_ag, orden["idComando"], mensaje="Ejecución simulada (prototipo).")
    assert comando(cliente, h_tecnico, orden["idComando"])["estado"] == "Simulado"
    [entrada] = bitacora(cliente, h_tecnico)
    assert (entrada["descripcion"], entrada["estadoResultante"], entrada["cerrada"]) == (
        "Actualización del SO (simulada)", "Simulado", True)


# ------------------------------------------------------------------ RF12
def test_cp43_escritorio_remoto_registra_inicio_y_fin(cliente, h_tecnico):
    id_equipo, h_ag = enrolar(cliente)
    id_c = ordenar(cliente, h_tecnico, id_equipo, tipo="EscritorioRemoto").json()["idComando"]
    assert comando(cliente, h_tecnico, id_c)["sesionActiva"] is False  # esperando al equipo
    pendientes(cliente, h_ag)
    informar(cliente, h_ag, id_c, mensaje="Sesión simulada aceptada.")
    c = comando(cliente, h_tecnico, id_c)
    assert c["sesionActiva"] is True and c["inicioSesion"] and c["estado"] == "Entregado"
    [entrada] = bitacora(cliente, h_tecnico)
    assert entrada["cerrada"] is False  # sesión en curso: la entrada sigue abierta
    r = cliente.post(f"/api/panel/comandos/{id_c}/terminar-sesion", headers=h_tecnico)
    assert r.status_code == 200 and r.json()["estado"] == "Simulado" and r.json()["sesionActiva"] is False
    [entrada] = bitacora(cliente, h_tecnico)
    assert entrada["estadoResultante"] == "Simulado"
    assert entrada["cerrada"] is True and entrada["fechaOrden"] <= entrada["fechaResultado"]  # inicio y fin
    assert cliente.post(f"/api/panel/comandos/{id_c}/terminar-sesion", headers=h_tecnico).status_code == 422


def test_cp44_terminar_sesion_fuera_de_su_estado(cliente, h_tecnico):
    id_equipo, h_ag = enrolar(cliente)
    id_c = ordenar(cliente, h_tecnico, id_equipo, tipo="EscritorioRemoto").json()["idComando"]
    # Antes de que el equipo acepte: no hay sesión que terminar.
    assert cliente.post(f"/api/panel/comandos/{id_c}/terminar-sesion", headers=h_tecnico).status_code == 422
    # Una orden de otro tipo no es una sesión.
    id_r = ordenar(cliente, h_tecnico, id_equipo, tipo="ReiniciarApagar", modo="Reiniciar").json()["idComando"]
    assert cliente.post(f"/api/panel/comandos/{id_r}/terminar-sesion", headers=h_tecnico).status_code == 422
    # Si el equipo rechaza la sesión, la orden queda Fallida y la entrada se cierra.
    pendientes(cliente, h_ag)
    informar(cliente, h_ag, id_c, exito=False, mensaje="No hay sesión interactiva")
    assert comando(cliente, h_tecnico, id_c)["estado"] == "Fallido"
    assert cliente.post("/api/panel/comandos/no-existe/terminar-sesion", headers=h_tecnico).status_code == 404


def test_cp44b_sesion_remota_no_terminada_expira(cliente, contenedor, h_tecnico):
    id_equipo, h_ag = enrolar(cliente)
    id_c = ordenar(cliente, h_tecnico, id_equipo, tipo="EscritorioRemoto").json()["idComando"]
    pendientes(cliente, h_ag)
    informar(cliente, h_ag, id_c)
    assert len(contenedor.acciones.expirar_vencidos(ahora() + timedelta(minutes=61))) == 1
    contenedor.bd.commit()
    assert bitacora(cliente, h_tecnico)[0]["estadoResultante"] == "Expirado"


# ------------------------------------------------------------------ RF15 (registro del aviso)
@pytest.mark.parametrize("desenlace", ["EjecutarAhora", "CuentaTerminada", "Pospuesto", "SinSesionAbierta"])
def test_cp45_el_desenlace_del_aviso_queda_registrado(cliente, h_tecnico, desenlace):
    id_equipo, h_ag = enrolar(cliente)
    id_c = ordenar(cliente, h_tecnico, id_equipo, tipo="ReiniciarApagar", modo="Reiniciar").json()["idComando"]
    pendientes(cliente, h_ag)
    r = cliente.post(f"/api/agente/comandos/{id_c}/resultado", headers=h_ag,
                     json={"exito": True, "desenlaceAviso": desenlace})
    assert r.status_code == 204
    assert comando(cliente, h_tecnico, id_c)["desenlaceAviso"] == desenlace


def test_cp45b_desenlace_desconocido_se_rechaza(cliente, h_tecnico):
    id_equipo, h_ag = enrolar(cliente)
    id_c = ordenar(cliente, h_tecnico, id_equipo, tipo="ActualizarSO").json()["idComando"]
    pendientes(cliente, h_ag)
    r = cliente.post(f"/api/agente/comandos/{id_c}/resultado", headers=h_ag,
                     json={"exito": True, "desenlaceAviso": "Ignorado"})
    assert r.status_code == 422
    assert comando(cliente, h_tecnico, id_c)["estado"] == "Entregado"  # no cambió


# ------------------------------------------------------------------ RNF07 para las acciones nuevas
@pytest.mark.parametrize("cuerpo", [{"tipo": "ActualizarSO"}, {"tipo": "EscritorioRemoto"}])
def test_cp46_acciones_nuevas_exigen_sesion_y_permiso(cliente, h_tecnico, cuerpo):
    id_equipo, _ = enrolar(cliente)
    assert cliente.post(f"/api/panel/equipos/{id_equipo}/comandos", json=cuerpo).status_code == 401
    assert cliente.get("/api/panel/catalogo").status_code == 401
    assert ordenar(cliente, h_tecnico, id_equipo, **cuerpo).status_code == 201  # el Técnico sí puede (Tabla 5 del ERS)
