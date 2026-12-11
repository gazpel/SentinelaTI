"""Carga datos de demostración: 20 equipos ficticios con 30 días de lecturas, inventario, estado de las
actualizaciones, alertas y órdenes de los cinco tipos.

Uso (desde backend/):
    python -m scripts.sembrar_demo            # usa SENTINELA_BD_URL o sentinela.sqlite3
    python -m scripts.sembrar_demo --reiniciar  # borra la base antes de sembrar
    python -m scripts.sembrar_demo --reiniciar --equipos 200   # prueba de rendimiento de RNF08

Crea además un usuario Técnico de prueba (tecnico@sentinela.local / Tecnico.2026).
Todos los datos son ficticios.
"""
import argparse
import math
import random
from datetime import timedelta

from sqlalchemy import insert

from app.aplicacion.servicio_enrolamiento import DatosEquipo
from app.config import Configuracion
from app.dominio.base import Base, ahora, nuevo_id
from app.dominio.enumeraciones import DesenlaceAviso, ModoApagado, TipoAccion
from app.dominio.monitoreo import AplicacionInstalada, EstadoActualizacionSO, Inventario, Lectura, UsoDisco
from app.dominio.usuarios import Sesion, Tecnico
from app.infraestructura.bd import crear_motor, crear_tablas, fabrica_sesiones
from app.infraestructura.seguridad import hashear_contrasena
from app.main import crear_app, preparar_base
from app.presentacion.dependencias import Contenedor
from app.dominio.acciones import ResultadoEjecucion

# (nombre, último usuario, perfil): el perfil decide cómo se ven sus métricas.
EQUIPOS = [
    ("PC-OPS-022", "jperez", "cpu_critica"), ("PC-FIN-031", "mrojas", "disco_critico"),
    ("PC-RRHH-008", "csoto", "ram_alta"), ("PC-VEN-017", "fvaldes", "ram_alta"),
    ("PC-BOD-002", "lmunoz", "desconectado"), ("PC-ADM-040", "agarcia", "desconectado"),
    ("PC-FIN-014", "adiaz", "normal"), ("PC-FIN-015", "pnavarro", "normal"),
    ("PC-OPS-010", "rtorres", "normal"), ("PC-OPS-011", "bfuentes", "normal"),
    ("PC-OPS-012", "kreyes", "normal"), ("PC-RRHH-001", "dcastro", "normal"),
    ("PC-RRHH-002", "ivargas", "normal"), ("PC-VEN-003", "tmorales", "normal"),
    ("PC-VEN-004", "nherrera", "normal"), ("PC-ADM-005", "eortiz", "normal"),
    ("PC-ADM-006", "gsilva", "normal"), ("PC-BOD-007", "hpizarro", "normal"),
    ("PC-SOP-008", "ojara", "normal"), ("PC-SOP-009", "vespinoza", "sin_sensor"),
]
# Aplicaciones típicas de una oficina (nombre, versión, editor) para el inventario ficticio (RF03).
APLICACIONES_BASE = [
    ("Microsoft Edge", "131.0.2903.86", "Microsoft Corporation"), ("Microsoft 365 Apps para empresas", "16.0.18129", "Microsoft Corporation"),
    ("Microsoft Teams", "24295.605.3225", "Microsoft Corporation"), ("Google Chrome", "131.0.6778.109", "Google LLC"),
    ("Adobe Acrobat Reader (64-bit)", "24.005.20320", "Adobe"), ("7-Zip 24.08 (x64)", "24.08", "Igor Pavlov"),
    ("Microsoft Visual C++ 2015-2022 Redistributable (x64)", "14.42.34433", "Microsoft Corporation"),
    ("Zoom Workplace (64-bit)", "6.2.11", "Zoom Video Communications, Inc."), ("Cliente VPN corporativo", "5.1.2", "Fortinet Inc"),
    ("Antivirus corporativo", "7.2.4", "ESET, spol. s r.o."), ("Intel(R) Graphics Driver", "31.0.101.5592", "Intel Corporation"),
    ("Realtek Audio Driver", "6.0.9618.1", "Realtek Semiconductor Corp."),
]
APLICACIONES_POR_AREA = {
    "FIN": [("Sistema contable ERP (cliente)", "9.4.1", "Proveedor ERP"), ("Microsoft Power BI Desktop", "2.138.1452", "Microsoft Corporation")],
    "OPS": [("Notepad++ (64-bit x64)", "8.7.1", "Notepad++ Team"), ("PuTTY release 0.82 (64-bit)", "0.82.0.0", "Simon Tatham")],
    "RRHH": [("Sistema de remuneraciones (cliente)", "3.2.0", "Proveedor RR. HH.")],
    "VEN": [("CRM de ventas (escritorio)", "12.1.4", "Proveedor CRM")],
    "BOD": [("Lector de códigos de barras", "2.4.0", "Proveedor de bodega")],
    "ADM": [("LibreOffice 24.8.3.2", "24.8.3.2", "The Document Foundation")],
    "SOP": [("Wireshark 4.4.2 x64", "4.4.2", "The Wireshark developer community"), ("Notepad++ (64-bit x64)", "8.7.1", "Notepad++ Team")],
}
DIAS_HISTORIAL = 30
PASO = timedelta(minutes=30)
HORAS_DESDE_ARRANQUE = 26.5  # los equipos de demostración se reinician cada 72 h


def valores(perfil: str, t: float, r: random.Random) -> tuple[float, float, float, float | None]:
    """CPU, RAM, disco y temperatura con un ciclo diario (más carga en horario laboral) y ruido."""
    hora = (t / 3600) % 24
    jornada = max(0.0, math.sin((hora - 7) / 12 * math.pi))
    cpu = 12 + 45 * jornada + r.gauss(0, 6)
    ram = 45 + 20 * jornada + r.gauss(0, 4)
    disco = 55 + r.gauss(0, 0.5)
    if perfil == "ram_alta":
        ram += 30
    if perfil == "disco_critico":
        disco = 97
    temperatura = None if perfil == "sin_sensor" else 42 + cpu * 0.35 + r.gauss(0, 2)
    clamp = lambda v: max(0.0, min(100.0, v))
    return clamp(cpu), clamp(ram), clamp(disco), temperatura


def inventario_ficticio(nombre: str, equipo, r: random.Random, momento) -> Inventario:
    area = nombre.split("-")[1]
    apps = APLICACIONES_BASE + APLICACIONES_POR_AREA.get(area, [])
    return Inventario(fecha_reporte=momento - timedelta(hours=r.randint(1, 20)), modelo=equipo.modelo,
                      sistema_operativo=equipo.sistema_operativo, direccion_ip=equipo.direccion_ip,
                      ultimo_usuario=equipo.ultimo_usuario,
                      aplicaciones=[AplicacionInstalada(nombre=n, version=v, editor=e) for n, v, e in apps])


def sembrar(cfg: Configuracion, reiniciar: bool, cantidad: int = len(EQUIPOS)) -> None:
    motor = crear_motor(cfg.url_bd)
    if reiniciar:
        Base.metadata.drop_all(motor)
    crear_tablas(motor)
    app = crear_app(cfg)
    app.state.motor, app.state.fabrica_sesiones = motor, fabrica_sesiones(motor)
    preparar_base(app)
    r = random.Random(2026)
    momento = ahora()

    with app.state.fabrica_sesiones() as bd:
        c = Contenedor(bd, cfg)
        if c.usuarios.obtener_por_correo("tecnico@sentinela.local") is None:
            c.usuarios.guardar(Tecnico(nombre="Técnico de turno", correo="tecnico@sentinela.local",
                                       hash_contrasena=hashear_contrasena("Tecnico.2026"), activo=True,
                                       intentos_fallidos=0))
        admin = c.usuarios.obtener_por_correo(cfg.correo_admin)
        tecnico = c.usuarios.obtener_por_correo("tecnico@sentinela.local")
        tokens = {}
        equipos = list(EQUIPOS)
        for j in range(len(EQUIPOS), cantidad):  # equipos adicionales para la prueba de RNF08
            area = ["FIN", "OPS", "RRHH", "VEN", "ADM", "BOD", "SOP"][j % 7]
            equipos.append((f"PC-{area}-{100 + j:03d}", f"usuario{j:03d}", "normal"))
        for i, (nombre, usuario, perfil) in enumerate(equipos):
            equipo, token = c.enrolamiento.enrolar(cfg.codigo_enrolamiento, DatosEquipo(
                nombre=nombre, numero_serie=f"DEMO-{1000 + i}", modelo=r.choice(["HP ProDesk 400 G7", "Lenovo ThinkCentre M70q", "Dell OptiPlex 7090"]),
                sistema_operativo=r.choice(["Windows 11 Pro 23H2", "Windows 10 Pro 22H2"]),
                direccion_ip=f"10.0.{1 + i // 200}.{10 + i % 200}", ultimo_usuario=usuario))
            equipo.fecha_enrolamiento = momento - timedelta(days=DIAS_HISTORIAL + 1)
            tokens[nombre] = (equipo, token)
            fin = momento - (timedelta(hours=3) if perfil == "desconectado" else timedelta(minutes=r.randint(1, 4)))
            # Historial masivo con inserciones directas (rápido); la última lectura pasa por el servicio.
            filas_lectura, filas_disco = [], []
            t = fin - timedelta(days=DIAS_HISTORIAL)
            ultimo_arranque = fin - timedelta(hours=HORAS_DESDE_ARRANQUE)
            while t < fin - PASO:
                cpu, ram, disco, temp = valores(perfil, t.timestamp(), r)
                id_l = nuevo_id()
                filas_lectura.append(dict(id_lectura=id_l, equipo_id=equipo.id_equipo, marca_tiempo=t, uso_cpu=cpu,
                                          uso_ram=ram, temperatura_cpu=temp, horas_encendido=((t - ultimo_arranque).total_seconds() / 3600) % 72))
                filas_disco.append(dict(id_uso=nuevo_id(), lectura_id=id_l, unidad="C:", uso_porcentaje=disco))
                t += PASO
            bd.execute(insert(Lectura), filas_lectura)
            bd.execute(insert(UsoDisco), filas_disco)
            cpu, ram, disco, temp = valores(perfil, fin.timestamp(), r)
            if perfil == "cpu_critica":
                cpu = 98.5
            c.recepcion.recibir_lectura(token, Lectura(
                marca_tiempo=fin, uso_cpu=cpu, uso_ram=ram, temperatura_cpu=temp, horas_encendido=HORAS_DESDE_ARRANQUE,
                discos=[UsoDisco(unidad="C:", uso_porcentaje=disco), UsoDisco(unidad="D:", uso_porcentaje=31.0)]))
            # RF03 y RF04: inventario y estado de las actualizaciones del último reporte diario.
            if perfil != "desconectado" or r.random() < 0.5:
                c.recepcion.recibir_inventario(token, inventario_ficticio(nombre, equipo, r, momento))
                pendientes = None if perfil == "sin_sensor" else r.choice([0, 0, 1, 2, 3, 5, 8])
                c.recepcion.recibir_estado_so(token, EstadoActualizacionSO(
                    fecha_reporte=momento - timedelta(hours=r.randint(1, 20)), pendientes=pendientes,
                    fecha_ultima_instalada=momento - timedelta(days=r.randint(2, 40), hours=r.randint(0, 23))))
        c.disponibilidad.detectar_desconectados()

        # Órdenes de ejemplo con distintos desenlaces, para la bitácora y la vista Acciones.
        s_admin = Sesion("demo", admin, "", momento + timedelta(hours=1))
        s_tec = Sesion("demo", tecnico, "", momento + timedelta(hours=1))

        def orden(sesion, nombre, tipo, p, desenlace, hace, aviso=None, motivo="El usuario canceló el apagado (código 1116)."):
            equipo, token = tokens[nombre]
            comando = c.acciones.crear_comando(sesion, equipo.id_equipo, tipo, p)
            if desenlace == "cancelar":
                c.acciones.cancelar(sesion, comando.id_comando)
            elif desenlace in ("ok", "falla", "sesion"):
                c.acciones.comandos_pendientes(token)
                c.acciones.registrar_resultado(token, comando.id_comando, ResultadoEjecucion(
                    desenlace != "falla", None if desenlace != "falla" else motivo, aviso))
                if desenlace == "sesion":  # RF12: el técnico terminó la sesión 25 minutos después
                    c.acciones.terminar_sesion(sesion, comando.id_comando)
                    comando.fecha_resultado = comando.inicio_sesion + timedelta(minutes=25)
                    c.registros_bitacora.de_comando(comando.id_comando).fecha_resultado = comando.fecha_resultado
            # Se reparte la historia en los días anteriores (solo para que la demostración sea realista).
            entrada = c.registros_bitacora.de_comando(comando.id_comando)
            for objeto, campos in ((comando, ("fecha_orden", "fecha_entrega", "fecha_resultado", "inicio_sesion")),
                                   (entrada, ("fecha_orden", "fecha_resultado"))):
                for campo in campos:
                    if getattr(objeto, campo):
                        setattr(objeto, campo, getattr(objeto, campo) - hace)

        catalogo = {a.nombre: a for a in c.catalogo.obtener().aplicaciones()}
        orden(s_tec, "PC-FIN-014", TipoAccion.REINICIAR_APAGAR, {"modo": ModoApagado.REINICIAR.value}, "ok",
              timedelta(days=6, hours=3), DesenlaceAviso.CUENTA_TERMINADA)
        orden(s_tec, "PC-OPS-011", TipoAccion.INSTALAR_APP, {"idAplicacion": catalogo["Notepad++"].id_aplicacion}, "ok",
              timedelta(days=5, hours=2))
        orden(s_tec, "PC-VEN-003", TipoAccion.INSTALAR_APP, {"idAplicacion": catalogo["LibreOffice"].id_aplicacion}, "falla",
              timedelta(days=3, hours=6), motivo="winget terminó con código -1978335212: No package found matching input criteria.")
        orden(s_admin, "PC-ADM-005", TipoAccion.ACTUALIZAR_SO, {}, "ok", timedelta(days=3, hours=1), DesenlaceAviso.POSPUESTO)
        orden(s_tec, "PC-SOP-008", TipoAccion.ESCRITORIO_REMOTO, {}, "sesion", timedelta(days=1, hours=2))
        orden(s_tec, "PC-OPS-010", TipoAccion.REINICIAR_APAGAR, {"modo": ModoApagado.APAGAR.value}, "falla", timedelta(days=4, hours=7))
        orden(s_admin, "PC-RRHH-008", TipoAccion.REINICIAR_APAGAR, {"modo": ModoApagado.REINICIAR.value}, "cancelar", timedelta(days=2, hours=1))
        orden(s_admin, "PC-SOP-009", TipoAccion.FORMATEAR, {"nombreConfirmado": "PC-SOP-009"}, "ok", timedelta(days=1, hours=5),
              DesenlaceAviso.EJECUTAR_AHORA)
        orden(s_tec, "PC-BOD-002", TipoAccion.REINICIAR_APAGAR, {"modo": ModoApagado.REINICIAR.value}, "pendiente", timedelta(minutes=40))
        bd.commit()
    print(f"Listo: {cantidad} equipos, {DIAS_HISTORIAL} días de lecturas cada {int(PASO.total_seconds() // 60)} min.")
    print(f"Administrador: {cfg.correo_admin} / {cfg.clave_admin} · Técnico: tecnico@sentinela.local / Tecnico.2026")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--reiniciar", action="store_true", help="Borra todas las tablas antes de sembrar")
    p.add_argument("--equipos", type=int, default=len(EQUIPOS), help="Cantidad de equipos (mínimo 20)")
    a = p.parse_args()
    sembrar(Configuracion(), a.reiniciar, max(len(EQUIPOS), a.equipos))
