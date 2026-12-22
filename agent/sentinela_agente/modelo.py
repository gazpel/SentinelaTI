"""Estructuras de datos que el agente intercambia con la API (contrato IAgenteAPI)."""
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum


@dataclass
class UsoDisco:
    unidad: str
    uso_porcentaje: float


@dataclass
class Lectura:
    """Exactamente los campos de RF02 (RNF05: no se recolecta nada más)."""

    marca_tiempo: datetime
    uso_cpu: float
    uso_ram: float
    discos: list[UsoDisco]
    temperatura_cpu: float | None  # None = «no disponible», nunca 0
    horas_encendido: float

    def a_json(self) -> dict:
        return {
            "marcaTiempo": self.marca_tiempo.isoformat(),
            "usoCpu": round(self.uso_cpu, 1),
            "usoRam": round(self.uso_ram, 1),
            "discos": [{"unidad": d.unidad, "usoPorcentaje": round(d.uso_porcentaje, 1)} for d in self.discos],
            "temperaturaCpu": None if self.temperatura_cpu is None else round(self.temperatura_cpu, 1),
            "horasEncendido": round(self.horas_encendido, 2),
        }

    @classmethod
    def desde_json(cls, d: dict) -> "Lectura":
        return cls(
            marca_tiempo=datetime.fromisoformat(d["marcaTiempo"]), uso_cpu=d["usoCpu"], uso_ram=d["usoRam"],
            discos=[UsoDisco(x["unidad"], x["usoPorcentaje"]) for x in d["discos"]],
            temperatura_cpu=d["temperaturaCpu"], horas_encendido=d["horasEncendido"])


@dataclass
class DatosEquipo:
    nombre: str
    numero_serie: str
    modelo: str | None = None
    sistema_operativo: str | None = None
    direccion_ip: str | None = None
    ultimo_usuario: str | None = None

    def a_json(self) -> dict:
        d = asdict(self)
        return {"nombre": d["nombre"], "numeroSerie": d["numero_serie"], "modelo": d["modelo"],
                "sistemaOperativo": d["sistema_operativo"], "direccionIp": d["direccion_ip"],
                "ultimoUsuario": d["ultimo_usuario"]}


class TipoAccion(str, Enum):
    REINICIAR_APAGAR = "ReiniciarApagar"
    INSTALAR_APP = "InstalarApp"
    ACTUALIZAR_SO = "ActualizarSO"
    FORMATEAR = "Formatear"
    ESCRITORIO_REMOTO = "EscritorioRemoto"


@dataclass(frozen=True)
class OrdenComando:
    """DTO recibido del servidor (L4, C2)."""

    id_comando: str
    tipo: TipoAccion
    parametros: dict[str, str] = field(default_factory=dict)
    interrumpe_uso: bool = False
    simulado: bool = False

    @classmethod
    def desde_json(cls, d: dict) -> "OrdenComando":
        return cls(id_comando=d["idComando"], tipo=TipoAccion(d["tipo"]), parametros=d.get("parametros", {}),
                   interrumpe_uso=d.get("interrumpeUso", False), simulado=d.get("simulado", False))


class DesenlaceAviso(str, Enum):
    EJECUTAR_AHORA = "EjecutarAhora"
    CUENTA_TERMINADA = "CuentaTerminada"
    POSPUESTO = "Pospuesto"
    SIN_SESION_ABIERTA = "SinSesionAbierta"


@dataclass(frozen=True)
class ResultadoEjecucion:
    exito: bool
    mensaje: str | None = None
    desenlace_aviso: DesenlaceAviso | None = None  # RF15: se informa junto con el resultado
    simulado: bool = False  # la orden se recibió, pero el equipo no se modificó

    def a_json(self) -> dict:
        return {"exito": self.exito, "mensaje": self.mensaje, "simulado": self.simulado,
                "desenlaceAviso": self.desenlace_aviso.value if self.desenlace_aviso else None}


# ---- RF03 y RF04 (L6) --------------------------------------------------------------

@dataclass(frozen=True)
class AplicacionInstalada:
    nombre: str
    version: str | None = None
    editor: str | None = None


@dataclass
class Inventario:
    """RF03: hardware y aplicaciones instaladas (las mismas que lista «Aplicaciones instaladas» de Windows)."""

    marca_tiempo: datetime
    modelo: str | None
    sistema_operativo: str | None
    direccion_ip: str | None
    ultimo_usuario: str | None
    aplicaciones: list[AplicacionInstalada]

    def contiene(self, nombre: str) -> bool:
        return any(nombre.lower() in a.nombre.lower() for a in self.aplicaciones)

    def a_json(self) -> dict:
        return {"marcaTiempo": self.marca_tiempo.isoformat(), "modelo": self.modelo,
                "sistemaOperativo": self.sistema_operativo, "direccionIp": self.direccion_ip,
                "ultimoUsuario": self.ultimo_usuario,
                "aplicaciones": [{"nombre": a.nombre[:200], "version": (a.version or None) and a.version[:60],
                                  "editor": (a.editor or None) and a.editor[:200]} for a in self.aplicaciones]}


@dataclass
class EstadoActualizacionSO:
    """RF04. ``pendientes`` None = Windows Update no respondió."""

    marca_tiempo: datetime
    pendientes: int | None
    fecha_ultima_instalada: datetime | None

    def a_json(self) -> dict:
        return {"marcaTiempo": self.marca_tiempo.isoformat(), "pendientes": self.pendientes,
                "fechaUltimaInstalada": self.fecha_ultima_instalada.isoformat() if self.fecha_ultima_instalada else None}
