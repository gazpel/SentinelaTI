"""RF15: un clic o una tecla accidental no debe adelantar un reinicio. No abre ventanas: la decisión y el
mensaje del servicio se prueban con un reloj y un Windows simulados."""
import pytest

from sentinela_agente import sesion_windows as sw
from sentinela_agente.decision_aviso import DecisionAviso
from sentinela_agente.modelo import DesenlaceAviso
from sentinela_agente.notificador import PresentadorMensajeWTS

IZQ, DER = True, False


@pytest.mark.parametrize("lado", [IZQ, DER])
def test_los_primeros_segundos_no_aceptan_clics(lado):
    d = DecisionAviso(True, ahora=0)
    assert d.pulsar(lado, 2.9) is None and not d.confirmando
    assert d.botones(2.9) == (("Ejecutar ahora", False), ("Posponer 30 minutos", False))
    assert d.botones(3.0) == (("Ejecutar ahora", True), ("Posponer 30 minutos", True))


def test_ejecutar_ahora_exige_confirmar():
    d = DecisionAviso(True, ahora=0)
    assert d.pulsar(IZQ, 4) is None
    assert d.pulsar(DER, 4.5) is None  # la confirmación también parte bloqueada
    assert d.pulsar(DER, 5) is DesenlaceAviso.EJECUTAR_AHORA


@pytest.mark.parametrize("clics", [2, 4])
def test_un_doble_clic_no_confirma(clics):
    d = DecisionAviso(True, ahora=0)
    assert [d.pulsar(IZQ, 4 + i / 10) for i in range(clics)] == [None] * clics
    assert not d.confirmando  # cayó sobre «Volver»


def test_posponer_y_segundo_aviso():
    assert DecisionAviso(True, 0).pulsar(DER, 4) is DesenlaceAviso.POSPUESTO
    segundo = DecisionAviso(False, 0)
    assert segundo.botones(4) == (("Ejecutar ahora", True), ("Ya se pospuso una vez", False))
    assert segundo.pulsar(DER, 4) is None
    segundo.pulsar(IZQ, 4)
    assert segundo.pulsar(DER, 6) is DesenlaceAviso.EJECUTAR_AHORA


def presentar(respuestas, permitir=True, demora=10, segundos=300):
    """Cada mensaje tarda ``demora`` segundos en responderse. Devuelve (desenlace, mensajes, segundo final)."""
    reloj, mensajes, respuestas = [0.0], [], list(respuestas)

    def enviar(titulo, texto, plazo, preguntar):
        mensajes.append((texto, plazo))
        r = respuestas.pop(0)
        reloj[0] += plazo if r == sw.ID_TIEMPO_AGOTADO else demora
        return r

    def esperar(s):
        reloj[0] += s
    p = PresentadorMensajeWTS(enviar, esperar, lambda: reloj[0])
    return p.presentar("Su equipo se reiniciará", segundos, permitir), mensajes, reloj[0]


@pytest.mark.parametrize("respuestas, permitir, desenlace, termina", [
    ([sw.ID_SI, sw.ID_SI], True, DesenlaceAviso.EJECUTAR_AHORA, 20),
    ([sw.ID_NO], True, DesenlaceAviso.POSPUESTO, 10),
    ([sw.ID_SI, sw.ID_NO, sw.ID_NO], True, DesenlaceAviso.POSPUESTO, 30),
    ([sw.ID_TIEMPO_AGOTADO], True, DesenlaceAviso.CUENTA_TERMINADA, 300),
    ([sw.ID_SI, sw.ID_TIEMPO_AGOTADO], True, DesenlaceAviso.CUENTA_TERMINADA, 300),
    ([sw.ID_NO], False, DesenlaceAviso.CUENTA_TERMINADA, 300),  # ya no puede posponer: se espera la cuenta
    ([sw.ID_SI, sw.ID_SI], False, DesenlaceAviso.EJECUTAR_AHORA, 20),
    ([None], True, DesenlaceAviso.CUENTA_TERMINADA, 300),  # no se pudo mostrar: no se adelanta
])
def test_mensaje_del_servicio(respuestas, permitir, desenlace, termina):
    obtenido, _, fin = presentar(respuestas, permitir)
    assert (obtenido, fin) == (desenlace, termina)


def test_la_confirmacion_no_alarga_la_cuenta_regresiva():
    _, mensajes, _ = presentar([sw.ID_SI, sw.ID_NO, sw.ID_TIEMPO_AGOTADO])
    assert [plazo for _, plazo in mensajes] == [300, 290, 280]
    assert "¿Confirma?" in mensajes[1][0]


def test_no_es_la_opcion_por_defecto(monkeypatch):
    estilos = []

    class WtsFalso:
        def WTSSendMessageW(self, *a):
            estilos.append(a[6])
            return 1
    monkeypatch.setattr(sw, "sesion_activa", lambda: 1)
    monkeypatch.setattr(sw.ctypes, "windll", type("W", (), {"wtsapi32": WtsFalso()})(), raising=False)
    sw.enviar_mensaje("t", "x", 5, preguntar=True)
    assert estilos[0] & sw.MB_DEFBUTTON2 and estilos[0] & sw.MB_YESNO
