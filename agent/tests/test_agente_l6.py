"""Pruebas del agente agregadas en el L6: RF15 (aviso con posposición), RF09 (instalación con winget),
RF03/RF04 (ciclo diario y recolectores), RNF02 (token protegido) y RF10/RF12 (ejecutor simulado).
Casos CP-47 a CP-55 (CP-54 y CP-55: regresión de los defectos DEF-03 y DEF-04) y CP-57 (RNF11). Las pruebas marcadas «windows» leen el equipo real (pruebas de integración)."""
import json
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from sentinela_agente import sesion_windows
from sentinela_agente.almacen_token import ENCABEZADO, AlmacenToken
from sentinela_agente.ejecutores import EjecutorInstalacion, EjecutorSimulado
from sentinela_agente.modelo import DesenlaceAviso, OrdenComando, TipoAccion
from sentinela_agente.notificador import NotificadorUsuario, PresentadorAviso, PresentadorVentana, titulo_aviso
from sentinela_agente.recolectores import (
    RecolectorActualizaciones, RecolectorInventario, interpretar_fecha_iso)
from test_agente import agente, servidor  # noqa: F401  (fixtures compartidas)

windows = pytest.mark.skipif(platform.system() != "Windows", reason="lee el equipo Windows real")

REINICIO = OrdenComando("c1", TipoAccion.REINICIAR_APAGAR, {"modo": "Reiniciar"}, interrumpe_uso=True)


class PresentadorGuionado(PresentadorAviso):
    """Responde como lo haría el usuario final, en el orden indicado, y registra cada aviso mostrado."""

    def __init__(self, *respuestas: DesenlaceAviso):
        self.respuestas = list(respuestas)
        self.mostrados: list[tuple[str, int, bool]] = []

    def presentar(self, titulo, segundos, permitir_posponer):
        self.mostrados.append((titulo, segundos, permitir_posponer))
        return self.respuestas.pop(0)


def notificador(presentador, hay_sesion=True, esperas=None):
    esperas = esperas if esperas is not None else []
    return NotificadorUsuario(300, esperar=esperas.append, presentador=presentador, hay_sesion=lambda: hay_sesion)


# --------------------------------------------------------------------------- CP-47 aviso al usuario (RF15, CU08)
def test_cp47_cuenta_regresiva_de_5_minutos_sin_respuesta():
    p = PresentadorGuionado(DesenlaceAviso.CUENTA_TERMINADA)
    assert notificador(p).mostrar_aviso(REINICIO) is DesenlaceAviso.CUENTA_TERMINADA
    assert p.mostrados == [("Su equipo se reiniciará", 300, True)]


def test_cp47b_ejecutar_ahora_no_espera():
    esperas = []
    p = PresentadorGuionado(DesenlaceAviso.EJECUTAR_AHORA)
    assert notificador(p, esperas=esperas).mostrar_aviso(REINICIO) is DesenlaceAviso.EJECUTAR_AHORA
    assert esperas == []


def test_cp47c_posponer_una_sola_vez_30_minutos():
    esperas = []
    p = PresentadorGuionado(DesenlaceAviso.POSPUESTO, DesenlaceAviso.CUENTA_TERMINADA)
    assert notificador(p, esperas=esperas).mostrar_aviso(REINICIO) is DesenlaceAviso.POSPUESTO
    assert esperas == [1800]                                # 30 minutos exactos
    assert [m[2] for m in p.mostrados] == [True, False]     # el segundo aviso ya no permite posponer


def test_cp47d_sin_sesion_abierta_se_omite_el_aviso():
    p = PresentadorGuionado()
    assert notificador(p, hay_sesion=False).mostrar_aviso(REINICIO) is DesenlaceAviso.SIN_SESION_ABIERTA
    assert p.mostrados == []


@pytest.mark.parametrize("orden, titulo", [
    (REINICIO, "Su equipo se reiniciará"),
    (OrdenComando("c", TipoAccion.REINICIAR_APAGAR, {"modo": "Apagar"}, True), "Su equipo se apagará"),
    (OrdenComando("c", TipoAccion.ACTUALIZAR_SO, {}, True), "Se actualizará el sistema operativo de su equipo"),
    (OrdenComando("c", TipoAccion.FORMATEAR, {}, True), "Su equipo se formateará"),
])
def test_cp47e_texto_del_aviso_en_lenguaje_simple(orden, titulo):
    assert titulo_aviso(orden) == titulo


def test_cp47f_el_desenlace_viaja_con_el_resultado(agente, servidor):
    agente.notificador = notificador(PresentadorGuionado(DesenlaceAviso.EJECUTAR_AHORA))
    agente.ejecutar_comando(REINICIO)
    assert servidor.resultados["c1"]["desenlaceAviso"] == "EjecutarAhora"
    # Una orden que no interrumpe el uso no muestra aviso ni informa desenlace (CU07 1b).
    agente.notificador = notificador(PresentadorGuionado())
    agente.ejecutar_comando(OrdenComando("c2", TipoAccion.ESCRITORIO_REMOTO, {}, interrumpe_uso=False, simulado=True))
    assert servidor.resultados["c2"]["desenlaceAviso"] is None


# --------------------------------------------------------------------------- CP-48 instalación con winget (RF09)
def proceso(codigo=0, stdout="", stderr="", llamadas=None, error=None):
    def ejecutar(args, **kw):
        if llamadas is not None:
            llamadas.append(args)
        if error:
            raise error
        return type("R", (), {"returncode": codigo, "stdout": stdout, "stderr": stderr})()
    return ejecutar


INSTALAR_7ZIP = OrdenComando("c3", TipoAccion.INSTALAR_APP, {"identificadorWinget": "7zip.7zip", "nombre": "7-Zip"})


def test_cp48_instalacion_silenciosa_con_winget(monkeypatch):
    monkeypatch.setattr("sentinela_agente.ejecutores.platform.system", lambda: "Windows")
    llamadas = []
    r = EjecutorInstalacion(True, proceso(llamadas=llamadas)).ejecutar(INSTALAR_7ZIP)
    assert r.exito and not r.simulado and r.mensaje == "7-Zip instalada."
    args = llamadas[0]
    assert args[:5] == ["winget", "install", "--id", "7zip.7zip", "--exact"]
    assert "--silent" in args and "--disable-interactivity" in args  # «sin intervención del usuario final»


def test_cp48b_modo_seguro_no_instala():
    llamadas = []
    r = EjecutorInstalacion(False, proceso(llamadas=llamadas)).ejecutar(INSTALAR_7ZIP)
    assert r.exito and r.simulado and "Modo seguro" in r.mensaje and llamadas == []


@pytest.mark.parametrize("ejecutar, esperado", [
    (proceso(codigo=-1978335212, stdout="No package found matching input criteria."), "código -1978335212: No package"),
    (proceso(error=FileNotFoundError()), "winget no está disponible"),
    (proceso(error=subprocess.TimeoutExpired("winget", 900)), "superó 15 minutos"),
])
def test_cp48c_fallos_de_winget_se_informan(monkeypatch, ejecutar, esperado):
    monkeypatch.setattr("sentinela_agente.ejecutores.platform.system", lambda: "Windows")
    r = EjecutorInstalacion(True, ejecutar).ejecutar(INSTALAR_7ZIP)
    assert not r.exito and esperado in r.mensaje


@pytest.mark.parametrize("identificador", ["", "7zip.7zip & del C:\\x", "a b"])
def test_cp48d_identificador_invalido_no_llega_a_winget(identificador):
    llamadas = []
    r = EjecutorInstalacion(True, proceso(llamadas=llamadas)).ejecutar(
        OrdenComando("c", TipoAccion.INSTALAR_APP, {"identificadorWinget": identificador}))
    assert not r.exito and llamadas == []


class InventarioConApps:
    def __init__(self):
        self.apps = []

    def leer_hardware(self):
        from sentinela_agente.modelo import DatosEquipo
        return DatosEquipo(nombre="VM-PRUEBA", numero_serie="S-1")

    def leer_inventario(self):
        from sentinela_agente.modelo import AplicacionInstalada, Inventario
        return Inventario(datetime.now(timezone.utc), "VM", "Windows 11", "10.0.0.5", "usuario",
                          [AplicacionInstalada(n) for n in self.apps])


def test_cp48e_despues_de_instalar_envia_el_inventario_actualizado(agente, servidor):
    inv = InventarioConApps()
    agente.inventario = inv

    class WingetFalso(EjecutorInstalacion):
        def ejecutar(self, o):
            inv.apps.append("7-Zip 24.08 (x64)")
            return super().ejecutar(o)

    agente.ejecutores = [WingetFalso(False)]
    agente.ejecutar_comando(INSTALAR_7ZIP)
    assert servidor.resultados["c3"]["exito"] is True
    assert [a["nombre"] for a in servidor.inventarios[-1]["aplicaciones"]] == ["7-Zip 24.08 (x64)"]


# --------------------------------------------------------------------------- CP-49 ciclo diario (RF03, RF04)
class ActualizacionesFalsas:
    def leer_estado(self):
        from sentinela_agente.modelo import EstadoActualizacionSO
        return EstadoActualizacionSO(datetime.now(timezone.utc), 4, datetime(2026, 12, 1, tzinfo=timezone.utc))


def test_cp49_ciclo_diario_envia_inventario_y_actualizaciones(agente, servidor):
    agente.inventario, agente.actualizaciones = InventarioConApps(), ActualizacionesFalsas()
    assert agente.ciclo_diario() is True
    assert len(servidor.inventarios) == 1 and servidor.estados_so[0]["pendientes"] == 4
    assert servidor.estados_so[0]["fechaUltimaInstalada"].startswith("2026-12-01")


def test_cp49b_sin_conexion_el_ciclo_diario_se_reintenta(agente, servidor):
    agente.inventario, agente.actualizaciones = InventarioConApps(), ActualizacionesFalsas()
    servidor.en_linea = False
    assert agente.ciclo_diario() is False  # iniciar() lo reintenta en 15 minutos
    servidor.en_linea = True
    assert agente.ciclo_diario() is True


def test_cp49c_un_fallo_al_leer_el_equipo_no_detiene_el_agente(agente):
    class Roto:
        def leer_estado(self):
            raise RuntimeError("COM no disponible")
    agente.inventario, agente.actualizaciones = InventarioConApps(), Roto()
    assert agente.ciclo_diario() is False


# --------------------------------------------------------------------------- CP-50 recolectores reales (RF01, RF03)
@windows
def test_cp50_datos_de_enrolamiento_del_equipo_real():
    """Regresión de DEF-01: leer_hardware() fallaba con AttributeError en un equipo real."""
    d = RecolectorInventario().leer_hardware()
    assert d.nombre == platform.node() and d.numero_serie and d.sistema_operativo.startswith("Windows")


@windows
def test_cp50b_aplicaciones_coinciden_con_las_de_windows():
    """Oráculo independiente: la misma lista que construye «Aplicaciones instaladas», leída con PowerShell."""
    oraculo = Path(__file__).with_name("oraculo_aplicaciones.ps1")
    salida = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(oraculo)],
                            capture_output=True, text=True, encoding="utf-8", timeout=60).stdout
    esperadas = {linea.strip().lower() for linea in salida.splitlines() if linea.strip()}
    obtenidas = {a.nombre.lower() for a in RecolectorInventario().leer_aplicaciones()}
    assert obtenidas == esperadas and len(obtenidas) > 0


# --------------------------------------------------------------------------- CP-51 actualizaciones (RF04)
@pytest.mark.parametrize("texto, esperado", [
    ("2026-12-09T23:50:45.0000000Z", datetime(2026, 12, 9, 23, 50, 45, tzinfo=timezone.utc)),
    ("2026-12-09T23:50:45.1234567+00:00", datetime(2026, 12, 9, 23, 50, 45, 123456, tzinfo=timezone.utc)),
    ("2026-12-09T23:50:45", datetime(2026, 12, 9, 23, 50, 45, tzinfo=timezone.utc)),
    ("", None), (None, None), ("no es fecha", None),
])
def test_cp51_fecha_de_windows_update(texto, esperado):
    assert interpretar_fecha_iso(texto) == esperado


@pytest.mark.parametrize("salida, esperado", [("4", 4), ("0", 0), (None, None), ("Error HRESULT", None)])
def test_cp51b_pendientes_no_disponibles_no_se_informan_como_cero(monkeypatch, salida, esperado):
    monkeypatch.setattr("sentinela_agente.recolectores._powershell", lambda *a, **k: salida)
    assert RecolectorActualizaciones().leer_estado().pendientes == esperado


# --------------------------------------------------------------------------- CP-52 token protegido (RNF01, RNF02)
@windows
def test_cp52_token_cifrado_con_dpapi(tmp_path):
    almacen = AlmacenToken(tmp_path)
    almacen.guardar("token-secreto-123")
    contenido = almacen.ruta.read_bytes()
    assert contenido.startswith(ENCABEZADO) and b"token-secreto-123" not in contenido
    assert AlmacenToken(tmp_path).leer() == "token-secreto-123"


@windows
def test_cp52b_token_del_l5_se_migra_y_uno_corrupto_obliga_a_reenrolar(tmp_path):
    (tmp_path / "token_agente.txt").write_text("token-l5", encoding="utf-8")
    almacen = AlmacenToken(tmp_path)
    assert almacen.leer() == "token-l5"
    assert not (tmp_path / "token_agente.txt").exists() and almacen.ruta.read_bytes().startswith(ENCABEZADO)
    almacen.ruta.write_bytes(ENCABEZADO + b"basura")  # p. ej. copiado desde otro equipo
    assert almacen.leer() is None


@windows
def test_cp52c_sesion_interactiva_detectada():
    assert sesion_windows.hay_sesion_interactiva() is True  # las pruebas corren con un usuario conectado
    assert sesion_windows.es_servicio() is False


# --------------------------------------------------------------------------- CP-53 ejecutor simulado (RF10, RF12)
@pytest.mark.parametrize("tipo, mensaje", [
    (TipoAccion.ACTUALIZAR_SO, "Ejecución simulada"), (TipoAccion.FORMATEAR, "Ejecución simulada"),
    (TipoAccion.ESCRITORIO_REMOTO, "Sesión de escritorio remoto simulada aceptada"),
])
def test_cp53_ejecutor_simulado_no_toca_el_equipo(tipo, mensaje):
    e = EjecutorSimulado()
    assert e.soporta(tipo) and not e.soporta(TipoAccion.INSTALAR_APP)
    r = e.ejecutar(OrdenComando("c", tipo, {}, simulado=True))
    assert r.exito and r.simulado and mensaje in r.mensaje


def test_contrato_json_del_resultado():
    from sentinela_agente.modelo import ResultadoEjecucion
    assert json.loads(json.dumps(ResultadoEjecucion(True, None, DesenlaceAviso.POSPUESTO).a_json())) == {
        "exito": True, "mensaje": None, "simulado": False, "desenlaceAviso": "Pospuesto"}


# ---------------------------------------------------------------- CP-54: ventana W3 en un proceso propio (DEF-03)

@pytest.mark.parametrize("permitir, salida, esperado", [
    (True, "EjecutarAhora\n", DesenlaceAviso.EJECUTAR_AHORA),
    (True, "registro previo\nPospuesto\n", DesenlaceAviso.POSPUESTO),
    (False, "CuentaTerminada\n", DesenlaceAviso.CUENTA_TERMINADA)])
def test_cp54_la_ventana_corre_en_otro_proceso_y_devuelve_el_desenlace(permitir, salida, esperado):
    llamadas = []
    p = PresentadorVentana(ejecutar_proceso=proceso(stdout=salida, llamadas=llamadas))
    assert p.presentar("Su equipo se reiniciará", 300, permitir_posponer=permitir) is esperado
    args = llamadas[0]
    assert args[:3] == [sys.executable, "-m", "sentinela_agente.ventana_aviso"]
    assert args[3:5] == ["Su equipo se reiniciará", "300"]
    assert ("--sin-posponer" in args) is (not permitir)


@pytest.mark.parametrize("fallo", [dict(error=OSError("sin escritorio")), dict(stdout=""), dict(stdout="basura")])
def test_cp54b_si_la_ventana_falla_se_respeta_la_cuenta_regresiva(fallo):
    esperas = []
    p = PresentadorVentana(ejecutar_proceso=proceso(**fallo), esperar=esperas.append)
    assert p.presentar("Su equipo se apagará", 300, permitir_posponer=True) is DesenlaceAviso.CUENTA_TERMINADA
    assert len(esperas) == 1 and 299 <= esperas[0] <= 300  # nunca se ejecuta antes de tiempo


@windows
@pytest.mark.ventanas
def test_cp54c_la_ventana_mostrada_desde_un_hilo_no_cierra_el_proceso():
    """Regresión de DEF-03: el agente muestra el aviso desde el hilo de cada orden; con la ventana en el
    mismo proceso, este terminaba con «Tcl_AsyncDelete» (código 3)."""
    codigo = ("import threading\n"
              "from sentinela_agente.notificador import PresentadorVentana\n"
              "r = []\n"
              "h = threading.Thread(target=lambda: r.append(PresentadorVentana().presentar('Prueba', 1, True)))\n"
              "h.start(); h.join()\n"
              "print(r[0].value)\n")
    r = subprocess.run([sys.executable, "-c", codigo], cwd=Path(__file__).resolve().parents[1],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().splitlines()[-1] == "CuentaTerminada"


# ---------------------------------------------------------------- CP-55: botones accesibles del aviso (DEF-04)

def _botones(h):
    import win32gui
    botones = {}
    win32gui.EnumChildWindows(h, lambda c, _: botones.__setitem__(
        win32gui.GetWindowText(c), (c, bool(win32gui.IsWindowEnabled(c))))
        if win32gui.GetClassName(c).lower() == "button" else None, None)
    return botones


def _abrir_ventana(*extra):
    import win32gui
    from sentinela_agente.ventana_aviso import TITULO_VENTANA
    proc = subprocess.Popen([sys.executable, "-m", "sentinela_agente.ventana_aviso", "Su equipo se reiniciará",
                             "20", *extra], cwd=Path(__file__).resolve().parents[1], stdout=subprocess.PIPE, text=True)
    fin = time.monotonic() + 15
    while time.monotonic() < fin:
        ventanas = []
        win32gui.EnumWindows(lambda h, _: ventanas.append(h) if win32gui.GetWindowText(h) == TITULO_VENTANA else None, None)
        for h in ventanas:
            botones = _botones(h)
            if len(botones) == 2:
                return proc, h, botones
        time.sleep(0.2)
    proc.kill()
    pytest.fail("la ventana W3 no apareció")


@windows
@pytest.mark.ventanas
@pytest.mark.parametrize("extra, boton, esperado, botones_esperados", [
    ((), "Ejecutar ahora", "EjecutarAhora", {"Ejecutar ahora": True, "Posponer 30 minutos": True}),
    ((), "Posponer 30 minutos", "Pospuesto", {"Ejecutar ahora": True, "Posponer 30 minutos": True}),
    (("--sin-posponer",), "Ya se pospuso una vez", "CuentaTerminada", {"Ejecutar ahora": True, "Ya se pospuso una vez": False}),
])
def test_cp55_botones_del_aviso_con_texto_accesible_y_operables(extra, boton, esperado, botones_esperados):
    import win32con
    import win32gui
    proc, h, botones = _abrir_ventana(*extra)
    assert not any(e for _, e in botones.values())  # recién aparecida, no acepta clics
    win32gui.PostMessage(botones[boton][0], win32con.BM_CLICK, 0, 0)
    time.sleep(3.5)
    assert {t: e for t, (_, e) in _botones(h).items()} == botones_esperados  # el clic temprano no hizo nada
    win32gui.PostMessage(botones[boton][0], win32con.BM_CLICK, 0, 0)  # un botón deshabilitado lo ignora
    if boton == "Ejecutar ahora":
        time.sleep(1.5)
        confirmacion = _botones(h)
        assert {t: e for t, (_, e) in confirmacion.items()} == {"Volver": True, "Sí, ejecutar ahora": True}
        win32gui.PostMessage(confirmacion["Sí, ejecutar ahora"][0], win32con.BM_CLICK, 0, 0)
    salida, _ = proc.communicate(timeout=60)
    assert salida.strip() == esperado


# ---------------------------------------------------------------- CP-57: ícono de bandeja (RNF11, RNF05)

def test_cp57_la_descripcion_lista_solo_los_datos_de_rf02_a_rf04():
    from sentinela_agente.bandeja import DESCRIPCION
    texto = DESCRIPCION.read_text(encoding="utf-8")
    for dato in ("CPU", "RAM", "disco", "Temperatura", "Horas encendido", "número de serie", "dirección IP",
                 "último usuario", "Aplicaciones instaladas", "actualizaciones pendientes"):
        assert dato.lower() in texto.lower(), dato
    for excluido in ("archivos", "correos", "sitios web", "teclado", "pantalla"):
        assert excluido in texto  # aparecen en «Qué NO se recolecta»
    assert "154 bis" in texto


@windows
def test_cp57b_el_icono_queda_visible_en_la_bandeja_con_su_menu():
    from sentinela_agente import bandeja
    icono = bandeja.iniciar_icono("https://sentinela.ejemplo")
    try:
        assert icono is not None
        fin = time.monotonic() + 10
        while not icono.visible and time.monotonic() < fin:
            time.sleep(0.1)
        assert icono.visible  # Windows aceptó el ícono en el área de notificación
        textos = [str(item.text) for item in icono.menu.items if item.text]
        assert bandeja.TEXTO_ICONO in textos and "¿Qué datos se recolectan?" in textos
        assert next(i for i in icono.menu.items if i.default).text == "¿Qué datos se recolectan?"
    finally:
        if icono:
            icono.stop()
