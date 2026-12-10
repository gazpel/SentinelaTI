"""Pruebas de integración IT-01 a IT-08: agente real ↔ API real (ver conftest.py)."""
import platform
from datetime import datetime, timezone

import pytest

from conftest import CODIGO, HardwareFijo, PresentadorGuionado, correr_ordenes, crear_agente
from sentinela_agente.ejecutores import EjecutorInstalacion, EjecutorReinicioApagado, EjecutorSimulado
from sentinela_agente.modelo import AplicacionInstalada, DesenlaceAviso, Inventario
from sentinela_agente.notificador import NotificadorUsuario
from sentinela_agente.recolectores import RecolectorInventario


def parque(api, h, **filtros):
    return api.get("/api/panel/equipos", headers=h, params=filtros).json()


def ordenar(api, h, id_equipo, **cuerpo):
    r = api.post(f"/api/panel/equipos/{id_equipo}/comandos", headers=h, json=cuerpo)
    assert r.status_code == 201, r.text
    return r.json()["idComando"]


def comando(api, h, id_comando):
    return api.get(f"/api/panel/comandos/{id_comando}", headers=h).json()


def bitacora(api, h):
    return api.get("/api/panel/bitacora", headers=h).json()


def id_del_equipo(api, h, nombre="VM-INTEGRACION"):
    return next(e["idEquipo"] for e in parque(api, h)["items"] if e["nombre"] == nombre)


def test_it01_enrolamiento_y_lectura_real_aparecen_en_el_parque(api, agente, h_tecnico):
    """RF01, RF02, RF05: el agente se enrola, mide con psutil y el técnico ve el equipo."""
    agente.ciclo_reporte()
    listado = parque(api, h_tecnico)
    assert listado["total"] == 1
    [e] = listado["items"]
    assert (e["nombre"], e["direccionIp"], e["ultimoUsuario"]) == ("VM-INTEGRACION", "10.0.0.50", "mperez")
    assert e["fechaUltimoReporte"] is not None and e["estado"] in ("Normal", "Advertencia", "Critico")
    detalle = api.get(f"/api/panel/equipos/{e['idEquipo']}", headers=h_tecnico).json()
    l = detalle["ultimaLectura"]
    assert 0 <= l["usoCpu"] <= 100 and 0 < l["usoRam"] <= 100 and l["discos"] and l["horasEncendido"] > 0
    assert agente.almacen.leer() and agente.cola.cantidad() == 0


def test_it02_reinicio_de_punta_a_punta_con_posposicion(api, agente, h_tecnico):
    """RF08, RF14, RF15, CU07 + CU08 + CU09: orden → entrega → aviso pospuesto → ejecución → bitácora."""
    agente.ciclo_reporte()
    agente.notificador = NotificadorUsuario(300, esperar=lambda s: None, presentador=PresentadorGuionado(
        DesenlaceAviso.POSPUESTO, DesenlaceAviso.CUENTA_TERMINADA))
    id_c = ordenar(api, h_tecnico, id_del_equipo(api, h_tecnico), tipo="ReiniciarApagar", modo="Reiniciar")
    assert comando(api, h_tecnico, id_c)["estado"] == "Pendiente"
    correr_ordenes(agente)  # sondeo del agente: recibe, avisa, ejecuta (modo seguro) e informa
    c = comando(api, h_tecnico, id_c)
    assert c["estado"] == "Ejecutado" and c["desenlaceAviso"] == "Pospuesto" and c["fechaEntrega"]
    [entrada] = bitacora(api, h_tecnico)
    assert (entrada["descripcion"], entrada["estadoResultante"], entrada["cerrada"]) == ("Reinicio", "Ejecutado", True)
    assert entrada["nombreUsuario"] == "Técnico Integración"


def test_it03_corte_de_red_la_cola_entrega_todo_en_orden(api, agente, red, h_tecnico):
    """RNF04 (versión corta del corte de 2 h): 4 lecturas sin red, reconexión, sin pérdidas ni duplicados."""
    agente.ciclo_reporte()
    red.en_linea = False
    for _ in range(4):
        agente.ciclo_reporte()
    assert agente.cola.cantidad() == 4
    red.en_linea = True
    agente.ciclo_reporte()
    assert agente.cola.cantidad() == 0
    id_e = id_del_equipo(api, h_tecnico)
    lecturas = api.get(f"/api/panel/equipos/{id_e}/lecturas", headers=h_tecnico, params={"rango": "24h"}).json()
    marcas = [l["marcaTiempo"] for l in lecturas]
    assert len(marcas) == 6 and marcas == sorted(marcas) and len(set(marcas)) == 6
    agente._reenviar_pendientes()  # un reenvío repetido no duplica
    assert len(api.get(f"/api/panel/equipos/{id_e}/lecturas", headers=h_tecnico, params={"rango": "24h"}).json()) == 6


class InventarioMutable(HardwareFijo):
    def __init__(self):
        super().__init__()
        self.apps = [AplicacionInstalada("Microsoft Edge", "131.0", "Microsoft Corporation")]

    def leer_inventario(self):
        d = self.datos
        return Inventario(datetime.now(timezone.utc), d.modelo, d.sistema_operativo, d.direccion_ip,
                          d.ultimo_usuario, list(self.apps))


def test_it04_instalacion_desde_el_catalogo_aparece_en_el_inventario(api, red, tmp_path, h_tecnico):
    """RF09 + RF03 (criterio de aceptación de RF09) con winget reemplazado por un doble."""
    inv = InventarioMutable()

    class WingetDoble(EjecutorInstalacion):
        def ejecutar(self, o):
            inv.apps.append(AplicacionInstalada("7-Zip 24.08 (x64)", "24.08", "Igor Pavlov"))
            return super().ejecutar(o)

    agente = crear_agente(api, red, tmp_path, inventario=inv,
                          ejecutores=[WingetDoble(False), EjecutorReinicioApagado(False), EjecutorSimulado()])
    agente.enrolar(CODIGO)
    agente.ciclo_diario()
    id_e = id_del_equipo(api, h_tecnico)
    nombres = lambda: [a["nombre"] for a in api.get(f"/api/panel/equipos/{id_e}", headers=h_tecnico).json()["inventario"]["aplicaciones"]]
    assert nombres() == ["Microsoft Edge"]
    siete_zip = next(a for a in api.get("/api/panel/catalogo", headers=h_tecnico).json() if a["nombre"] == "7-Zip")
    id_c = ordenar(api, h_tecnico, id_e, tipo="InstalarApp", idAplicacion=siete_zip["idAplicacion"])
    correr_ordenes(agente)
    assert comando(api, h_tecnico, id_c)["estado"] == "Ejecutado"
    assert "7-Zip 24.08 (x64)" in nombres()
    agente.cola.cerrar()


def test_it05_actualizacion_del_so_simulada(api, agente, h_tecnico):
    """RF10: Pendiente → Entregado → Ejecutado (simulado), con aviso, y queda en la bitácora."""
    id_c = ordenar(api, h_tecnico, id_del_equipo(api, h_tecnico), tipo="ActualizarSO")
    correr_ordenes(agente)
    c = comando(api, h_tecnico, id_c)
    assert (c["estado"], c["simulado"], c["desenlaceAviso"]) == ("Ejecutado", True, "CuentaTerminada")
    assert bitacora(api, h_tecnico)[0]["descripcion"] == "Actualización del SO (simulada)"


def test_it06_escritorio_remoto_simulado(api, agente, h_tecnico):
    """RF12: el agente acepta la sesión y el técnico la termina; la bitácora registra inicio y fin."""
    id_c = ordenar(api, h_tecnico, id_del_equipo(api, h_tecnico), tipo="EscritorioRemoto")
    correr_ordenes(agente)
    assert comando(api, h_tecnico, id_c)["sesionActiva"] is True
    r = api.post(f"/api/panel/comandos/{id_c}/terminar-sesion", headers=h_tecnico)
    assert r.json()["estado"] == "Ejecutado"
    [entrada] = bitacora(api, h_tecnico)
    assert entrada["cerrada"] and entrada["fechaOrden"] <= entrada["fechaResultado"]


@pytest.mark.skipif(platform.system() != "Windows", reason="lee el equipo Windows real")
def test_it07_inventario_real_del_equipo_llega_completo(api, red, tmp_path, h_tecnico):
    """RF03 con el recolector real: todas las aplicaciones que lee el agente quedan en el servidor."""
    real = RecolectorInventario()
    agente = crear_agente(api, red, tmp_path, inventario=real)
    agente.enrolar(CODIGO)
    assert agente.enviar_inventario() is True
    leidas = real.leer_aplicaciones()
    [e] = parque(api, h_tecnico)["items"]
    inventario = api.get(f"/api/panel/equipos/{e['idEquipo']}", headers=h_tecnico).json()["inventario"]
    assert len(inventario["aplicaciones"]) == len(leidas) > 0
    agente.cola.cerrar()


def test_it08_token_revocado_el_agente_se_reenrola_solo(api, agente, red, tmp_path, h_tecnico):
    """RF01 + CU02 3a: el mismo equipo se reenrola desde otra instalación (p. ej. reinstalación del agente);
    el token anterior queda revocado y el agente original se recupera sin intervención."""
    otro = crear_agente(api, red, tmp_path / "reinstalado")
    otro.enrolar(CODIGO)  # misma serie → revoca el token de «agente»
    agente.ciclo_reporte()  # 401 → se reenrola → la lectura queda en cola
    agente.ciclo_reporte()  # ahora envía la pendiente y la nueva
    assert agente.cola.cantidad() == 0 and parque(api, h_tecnico)["total"] == 1
    otro.cola.cerrar()
