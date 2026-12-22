"""Regresión de las fallas halladas al preparar la prueba real: el agente debe seguir vivo y conservar
las lecturas ante cortes de red, errores del servidor, un reloj mal puesto y un token revocado."""
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import httpx
import pytest

from sentinela_agente import agente as modulo_agente
from sentinela_agente.agente import AgenteSentinela
from sentinela_agente.cliente_api import ClienteAPI
from sentinela_agente.cola_local import ColaLocalLecturas
from sentinela_agente.config import ConfiguracionAgente
from sentinela_agente.espera import EsperaCreciente
from sentinela_agente.modelo import Lectura, OrdenComando, ResultadoEjecucion, TipoAccion, UsoDisco
from sentinela_agente.notificador import NotificadorUsuario
from test_agente import InventarioFalso, ServidorFalso

TOLERANCIA = timedelta(seconds=5)


def ahora():
    return datetime.now(timezone.utc)


def lectura(marca):
    return Lectura(marca, 10, 20, [UsoDisco("C:", 30)], None, 1)


class ServidorConFallas(ServidorFalso):
    """Agrega la cabecera Date (como el servidor real) y errores HTTP a pedido."""

    def __init__(self):
        super().__init__()
        self.falla: int | None = None
        self.desfase = timedelta(0)  # hora del servidor respecto de la del equipo
        self.rutas: list[str] = []

    def __call__(self, req):
        self.rutas.append(req.url.path)
        if self.en_linea and self.falla:
            r = httpx.Response(self.falla, text="error")
        else:
            r = super().__call__(req)
        r.headers["Date"] = format_datetime(ahora() + self.desfase, usegmt=True)
        return r


class RecolectorReal:
    """Marca con la hora local, igual que el recolector verdadero."""

    def componer_lectura(self):
        return lectura(ahora())


@pytest.fixture
def servidor():
    return ServidorConFallas()


@pytest.fixture
def crear(tmp_path, servidor, monkeypatch):
    monkeypatch.setattr(modulo_agente, "EsperaCreciente", lambda *a: EsperaCreciente(0.05, 0.1))
    creados = []

    def _crear(token="tok-1", recolector=None):
        cfg = ConfiguracionAgente(url_servidor="http://servidor", codigo_enrolamiento="COD", carpeta_datos=tmp_path,
                                  segundos_aviso=0)
        cliente = ClienteAPI(cfg.url_servidor, token, transporte=httpx.MockTransport(servidor))
        a = AgenteSentinela(cfg, cliente=cliente, recolector=recolector or RecolectorReal(),
                            inventario=InventarioFalso(), notificador=NotificadorUsuario(0))
        a.ciclo_diario = lambda: True
        creados.append(a)
        return a
    yield _crear
    for a in creados:
        a.detener()
        a.cola.cerrar()


def esperar(condicion, segundos=10):
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if condicion():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def en_marcha():
    corriendo = []

    def _iniciar(a):
        hilo = threading.Thread(target=a.iniciar, daemon=True)
        hilo.start()
        corriendo.append((a, hilo))
        return hilo
    yield _iniciar
    for a, hilo in corriendo:
        a.detener()
        hilo.join(5)


# ------------------------------------------------------------------ el ciclo principal sobrevive
def test_primer_arranque_sin_red_se_enrola_cuando_vuelve(crear, servidor, en_marcha):
    servidor.en_linea = False
    a = crear(token=None)
    hilo = en_marcha(a)
    assert not esperar(lambda: not hilo.is_alive(), 1)
    servidor.en_linea = True
    assert esperar(lambda: servidor.lecturas), "no se enroló ni reportó al volver la red"
    assert a.almacen.leer() == "tok-1"


@pytest.mark.parametrize("codigo", [500, 502, 503, 429, 404])
def test_error_del_servidor_no_mata_al_agente_ni_pierde_lecturas(crear, servidor, en_marcha, codigo):
    servidor.falla = codigo
    a = crear()
    hilo = en_marcha(a)
    assert esperar(lambda: servidor.rutas.count("/api/agente/lecturas") >= 2), "no reintentó"
    assert hilo.is_alive() and servidor.lecturas == [] and a.cola.cantidad() == 1
    servidor.falla = None
    # Se entrega sin esperar los 5 minutos del próximo reporte.
    assert esperar(lambda: len(servidor.lecturas) == 1 and a.cola.cantidad() == 0)


def test_error_inesperado_al_medir_no_mata_al_agente(crear, servidor, en_marcha):
    class RecolectorRoto:
        def componer_lectura(self):
            raise RuntimeError("contador dañado")
    hilo = en_marcha(crear(recolector=RecolectorRoto()))
    assert esperar(lambda: "/api/agente/comandos/pendientes" in servidor.rutas)  # sigue consultando órdenes
    assert hilo.is_alive()


def test_sin_codigo_de_enrolamiento_termina_con_mensaje(crear):
    a = crear(token=None)
    a.cfg.codigo_enrolamiento = ""
    with pytest.raises(SystemExit, match="Falta el código"):
        a.iniciar()


# ------------------------------------------------------------------ cola local
def test_lectura_invalida_se_descarta_sin_bloquear_a_las_siguientes(crear, servidor):
    a = crear()
    servidor.falla = 422
    a.cola.encolar(lectura(ahora()), timedelta(0))
    assert a._reenviar_pendientes() is True and a.cola.cantidad() == 0
    servidor.falla = None
    assert a.ciclo_reporte() is True and len(servidor.lecturas) == 1


def test_token_revocado_con_cola_pendiente_reenrola(crear, servidor):
    a = crear()
    servidor.en_linea = False
    a.ciclo_reporte()
    servidor.en_linea, servidor.token_valido = True, "tok-2"
    assert a.ciclo_reporte() is False
    assert a.almacen.leer() == "tok-2"
    assert a.ciclo_reporte() is True and len(servidor.lecturas) == 3


def test_cola_de_una_version_anterior_se_conserva(tmp_path):
    ruta, l = tmp_path / "cola.sqlite3", lectura(ahora())
    ColaLocalLecturas(ruta).cerrar()
    bd = sqlite3.connect(ruta)
    bd.executescript("DROP TABLE lecturas_pendientes; CREATE TABLE lecturas_pendientes "
                     "(marca_tiempo TEXT PRIMARY KEY, contenido TEXT NOT NULL);")
    import json
    bd.execute("INSERT INTO lecturas_pendientes VALUES (?, ?)", (l.marca_tiempo.isoformat(), json.dumps(l.a_json())))
    bd.commit()
    bd.close()
    cola = ColaLocalLecturas(ruta)
    assert [p.marca_tiempo for p in cola.pendientes()] == [l.marca_tiempo]
    cola.cerrar()


# ------------------------------------------------------------------ reloj del equipo mal puesto
@pytest.mark.parametrize("desfase", [timedelta(hours=-3), timedelta(hours=3), timedelta(days=-10)],
                         ids=["adelantado 3 h", "atrasado 3 h", "adelantado 10 días"])
def test_reloj_desfasado_se_corrige_con_la_hora_del_servidor(crear, servidor, desfase):
    a = crear()
    servidor.desfase = desfase
    servidor.en_linea = False
    a.ciclo_reporte()  # sin red: todavía no se conoce el desfase
    servidor.en_linea = True
    assert a.ciclo_reporte() is True  # corrige la que estaba en la cola
    assert a.ciclo_reporte() is True  # y las nuevas salen ya corregidas
    assert len(servidor.lecturas) == 3
    for marca in servidor.lecturas:
        assert abs(datetime.fromisoformat(marca) - (ahora() + desfase)) < TOLERANCIA


def test_diferencias_menores_de_reloj_no_alteran_la_marca(crear, servidor):
    servidor.desfase = timedelta(seconds=20)
    a = crear()
    a.ciclo_reporte()
    assert a.cliente.desfase_reloj == timedelta(0)
    assert abs(datetime.fromisoformat(servidor.lecturas[0]) - ahora()) < TOLERANCIA


# ------------------------------------------------------------------ resultado de las órdenes
def test_el_resultado_se_reintenta_si_el_servidor_falla(crear, servidor):
    a = crear()
    servidor.falla = 503
    hilo = threading.Thread(target=a.ejecutar_comando, args=(
        OrdenComando("c1", TipoAccion.REINICIAR_APAGAR, {"modo": "Reiniciar"}),))
    hilo.start()
    assert esperar(lambda: "/api/agente/comandos/c1/resultado" in servidor.rutas)
    servidor.falla = None
    hilo.join(5)
    assert servidor.resultados["c1"]["simulado"] is True


def test_un_resultado_rechazado_no_se_reintenta(crear, servidor):
    servidor.falla = 422
    assert crear()._informar_resultado("c1", ResultadoEjecucion(True)) is False
    assert servidor.rutas == ["/api/agente/comandos/c1/resultado"]


def test_la_espera_crece_hasta_el_maximo_y_se_reinicia():
    e = EsperaCreciente(5, 60, azar=lambda: 1.0)
    assert [e.siguiente() for _ in range(6)] == [5, 10, 20, 40, 60, 60]
    e.reiniciar()
    assert e.siguiente() == 5
    assert EsperaCreciente(5, 60, azar=lambda: 0.0).siguiente() == 2.5  # nunca menos de la mitad


# ------------------------------------------------------------------ servicio de Windows
@pytest.mark.parametrize("detencion_pedida, salidas", [(False, [1]), (True, [])])
def test_el_servicio_no_queda_en_ejecucion_con_el_agente_muerto(monkeypatch, tmp_path, detencion_pedida, salidas):
    pytest.importorskip("win32serviceutil")
    import win32event
    from sentinela_agente import servicio_windows as sw

    class AgenteRoto:
        def __init__(self, cfg): pass
        def iniciar(self): raise SystemExit("Falta el código")

    codigos = []
    monkeypatch.setenv("SENTINELA_DATOS", str(tmp_path))
    monkeypatch.setattr(sw, "AgenteSentinela", AgenteRoto)
    monkeypatch.setattr(sw, "configurar_registro", lambda carpeta: None)
    monkeypatch.setattr(sw.servicemanager, "LogMsg", lambda *a: None)
    monkeypatch.setattr(sw.logging, "shutdown", lambda: None)
    monkeypatch.setattr(sw.os, "_exit", codigos.append)
    s = sw.ServicioSentinela.__new__(sw.ServicioSentinela)
    s._evento_detener = win32event.CreateEvent(None, 0, 0, None)
    s.agente, s._detencion_pedida = None, detencion_pedida
    s.SvcDoRun()  # sin la corrección, esto no volvería nunca
    assert codigos == salidas
