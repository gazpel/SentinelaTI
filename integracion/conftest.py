"""Pruebas de integración agente ↔ API: el agente real (ClienteAPI, cola local, ejecutores) habla con la
API real (routers, servicios, repositorios y SQLite en memoria) dentro del mismo proceso. Solo se
reemplaza la red (para simular cortes) y lo que tocaría el equipo (shutdown, winget, aviso)."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Configuracion
from app.main import crear_app
from sentinela_agente.agente import AgenteSentinela
from sentinela_agente.cliente_api import ClienteAPI
from sentinela_agente.config import ConfiguracionAgente
from sentinela_agente.modelo import DatosEquipo, DesenlaceAviso
from sentinela_agente.notificador import NotificadorUsuario, PresentadorAviso

CODIGO = "CODIGO-INTEGRACION"
ADMIN = ("admin@integracion.cl", "Admin.Integra1")


class RedConmutable(httpx.BaseTransport):
    """Transporte hacia la API real que se puede «desconectar» para simular un corte de red."""

    def __init__(self, interno: httpx.BaseTransport):
        self.interno = interno
        self.en_linea = True

    def handle_request(self, request):
        if not self.en_linea:
            raise httpx.ConnectError("corte de red simulado", request=request)
        return self.interno.handle_request(request)


class PresentadorGuionado(PresentadorAviso):
    def __init__(self, *respuestas):
        self.respuestas = list(respuestas) or [DesenlaceAviso.CUENTA_TERMINADA]

    def presentar(self, titulo, segundos, permitir_posponer):
        return self.respuestas.pop(0) if len(self.respuestas) > 1 else self.respuestas[0]


class HardwareFijo:
    """Datos de enrolamiento fijos (los recolectores reales se prueban en CP-50)."""

    def __init__(self, nombre="VM-INTEGRACION", serie="SERIE-INT-1"):
        self.datos = DatosEquipo(nombre=nombre, numero_serie=serie, modelo="Virtual Machine",
                                 sistema_operativo="Windows 11 Pro", direccion_ip="10.0.0.50", ultimo_usuario="mperez")

    def leer_hardware(self):
        return self.datos


@pytest.fixture
def api():
    cfg = Configuracion()
    cfg.url_bd, cfg.tareas_periodicas, cfg.codigo_enrolamiento = "sqlite://", False, CODIGO
    cfg.correo_admin, cfg.clave_admin = ADMIN
    cfg.secreto_jwt = "secreto-de-integracion-de-al-menos-32-bytes"
    app = crear_app(cfg)
    with TestClient(app) as cliente:
        cliente.app_fastapi = app
        yield cliente


@pytest.fixture
def h_admin(api):
    r = api.post("/api/panel/sesion", json={"correo": ADMIN[0], "clave": ADMIN[1]})
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture
def h_tecnico(api, h_admin):
    api.post("/api/panel/usuarios", headers=h_admin,
             json={"nombre": "Técnico Integración", "correo": "tec@integracion.cl", "rol": "Tecnico", "clave": "Tecnico.123"})
    r = api.post("/api/panel/sesion", json={"correo": "tec@integracion.cl", "clave": "Tecnico.123"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture
def red(api):
    return RedConmutable(api._transport)


def crear_agente(api, red, carpeta, **kw) -> AgenteSentinela:
    cfg = ConfiguracionAgente(url_servidor=str(api.base_url), codigo_enrolamiento=CODIGO, carpeta_datos=carpeta,
                              segundos_aviso=0)
    cliente = ClienteAPI(cfg.url_servidor, transporte=red)
    kw.setdefault("inventario", HardwareFijo())
    kw.setdefault("notificador", NotificadorUsuario(0, presentador=PresentadorGuionado()))
    return AgenteSentinela(cfg, cliente=cliente, **kw)


@pytest.fixture
def agente(api, red, tmp_path):
    a = crear_agente(api, red, tmp_path)
    a.enrolar(CODIGO)
    yield a
    a.cola.cerrar()


def correr_ordenes(agente) -> None:
    for hilo in agente.ciclo_comandos():
        hilo.join()
