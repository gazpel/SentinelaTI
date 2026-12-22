"""Dominio — acciones remotas (L4: clases_dominio_l4_acciones.puml).

Comando (abstracta) con herencia de tabla única y sus cinco subclases:
ComandoReinicioApagado (real, RF08) y ComandoFormateo (simulado, RF11) desde el
L5; ComandoInstalacionApp (real con winget, RF09), ComandoActualizacionSO
(simulado, RF10) y ComandoEscritorioRemoto (simulado, RF12) desde el L6.

Ciclo de vida (L3 §3.8):
    Pendiente → Entregado → Ejecutado | Simulado | Fallido
    Pendiente → Cancelado          (el técnico la cancela antes de la entrega)
    Pendiente | Entregado → Expirado (nadie la ejecutó a tiempo)

Escritorio remoto (RF12): el resultado exitoso del agente significa «sesión
aceptada» (inicio); la orden sigue Entregada hasta que el técnico termina la
sesión (fin), y entonces pasa a Simulado.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, ErrorDominio, ahora, nuevo_id, tipo_enum
from .enumeraciones import DesenlaceAviso, EstadoComando, ModoApagado, TipoAccion
from .monitoreo import Equipo
from .usuarios import Usuario

# Plazos de expiración: una orden pendiente se descarta a las 24 h; una entregada,
# a los 60 min (5 min de aviso + 30 min de posposición de RF15 + margen).
VIGENCIA_PENDIENTE = timedelta(hours=24)
VIGENCIA_ENTREGADO = timedelta(minutes=60)


@dataclass(frozen=True)
class OrdenComando:
    """DTO sin comportamiento que viaja al agente (L4, cambio C2 y decisión D12)."""

    id_comando: str
    tipo: TipoAccion
    parametros: dict[str, str] = field(default_factory=dict)
    interrumpe_uso: bool = False
    simulado: bool = False


@dataclass(frozen=True)
class ResultadoEjecucion:
    exito: bool
    mensaje: str | None = None
    desenlace_aviso: DesenlaceAviso | None = None  # RF15: cómo terminó el aviso al usuario final
    simulado: bool = False  # el agente no modificó el equipo (modo seguro)

    @property
    def estado(self) -> EstadoComando:
        if not self.exito:
            return EstadoComando.FALLIDO
        return EstadoComando.SIMULADO if self.simulado else EstadoComando.EJECUTADO


class TransicionInvalida(ErrorDominio):
    pass


# ---- catálogo de aplicaciones aprobadas (RF09) ---------------------------------------

class AplicacionAprobada(Base):
    __tablename__ = "aplicaciones_aprobadas"

    id_aplicacion: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuevo_id)
    nombre: Mapped[str] = mapped_column(String(120))
    identificador_winget: Mapped[str] = mapped_column(String(120), unique=True)
    editor: Mapped[str | None] = mapped_column(String(120), nullable=True)
    activa: Mapped[bool] = mapped_column(Boolean, default=True)


class CatalogoAplicaciones:
    """Agrega las aplicaciones aprobadas (agregación 1 ◇ 0..* del L4). Solo las activas se pueden instalar."""

    def __init__(self, aplicaciones: list[AplicacionAprobada]):
        self._aplicaciones = {a.id_aplicacion: a for a in aplicaciones}

    def contiene(self, a: AplicacionAprobada | None) -> bool:
        return a is not None and a.id_aplicacion in self._aplicaciones and bool(a.activa)

    def aplicaciones(self) -> list[AplicacionAprobada]:
        return sorted((a for a in self._aplicaciones.values() if a.activa), key=lambda a: a.nombre.lower())


# Catálogo inicial: aplicaciones gratuitas de uso común en oficinas, con su identificador de winget.
CATALOGO_INICIAL = [
    ("7-Zip", "7zip.7zip", "Igor Pavlov"),
    ("Adobe Acrobat Reader", "Adobe.Acrobat.Reader.64-bit", "Adobe"),
    ("Google Chrome", "Google.Chrome", "Google LLC"),
    ("LibreOffice", "TheDocumentFoundation.LibreOffice", "The Document Foundation"),
    ("Mozilla Firefox", "Mozilla.Firefox", "Mozilla"),
    ("Notepad++", "Notepad++.Notepad++", "Notepad++ Team"),
    ("VLC media player", "VideoLAN.VLC", "VideoLAN"),
    ("Zoom Workplace", "Zoom.Zoom", "Zoom Video Communications"),
]


# ---- aviso al usuario final (RF15, CU08) ---------------------------------------------

class AvisoUsuario(Base):
    """Composición Comando ◆ AvisoUsuario (0..1) del L4: registra cómo terminó el aviso."""

    __tablename__ = "avisos_usuario"

    id_aviso: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuevo_id)
    comando_id: Mapped[str] = mapped_column(ForeignKey("comandos.id_comando"), unique=True)
    desenlace: Mapped[DesenlaceAviso] = mapped_column(tipo_enum(DesenlaceAviso))
    pospuesto: Mapped[bool] = mapped_column(Boolean, default=False)

    def registrar_desenlace(self, d: DesenlaceAviso) -> None:
        self.desenlace = d
        self.pospuesto = d is DesenlaceAviso.POSPUESTO


class Comando(Base):
    __tablename__ = "comandos"

    id_comando: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuevo_id)
    tipo_accion: Mapped[TipoAccion] = mapped_column(tipo_enum(TipoAccion))
    equipo_id: Mapped[str] = mapped_column(ForeignKey("equipos.id_equipo"), index=True)
    usuario_id: Mapped[str] = mapped_column(ForeignKey("usuarios.id_usuario"))
    estado: Mapped[EstadoComando] = mapped_column(tipo_enum(EstadoComando), default=EstadoComando.PENDIENTE)
    fecha_orden: Mapped[datetime] = mapped_column(DateTime, default=ahora)
    fecha_entrega: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    fecha_resultado: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    motivo_fallo: Mapped[str | None] = mapped_column(Text, nullable=True)
    simulado: Mapped[bool] = mapped_column(Boolean, default=False)
    # Atributos propios de cada subclase (tabla única).
    modo: Mapped[ModoApagado | None] = mapped_column(tipo_enum(ModoApagado), nullable=True)
    nombre_confirmado: Mapped[str | None] = mapped_column(String(120), nullable=True)
    aplicacion_id: Mapped[str | None] = mapped_column(ForeignKey("aplicaciones_aprobadas.id_aplicacion"), nullable=True)
    inicio_sesion: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # RF12

    equipo: Mapped[Equipo] = relationship(lazy="joined")
    usuario: Mapped[Usuario] = relationship(lazy="joined")
    aviso: Mapped[AvisoUsuario | None] = relationship(cascade="all, delete-orphan", lazy="selectin")

    __mapper_args__ = {"polymorphic_on": "tipo_accion", "polymorphic_abstract": True}

    # ---- contrato que define cada subclase ---------------------------------------
    def tipo(self) -> TipoAccion:
        return TipoAccion(self.tipo_accion)

    def interrumpe_uso(self) -> bool:
        raise NotImplementedError

    def parametros(self) -> dict[str, str]:
        return {}

    def descripcion(self) -> str:
        raise NotImplementedError

    # ---- comportamiento común ----------------------------------------------------
    def a_orden(self) -> OrdenComando:
        return OrdenComando(
            id_comando=self.id_comando,
            tipo=self.tipo(),
            parametros=self.parametros(),
            interrumpe_uso=self.interrumpe_uso(),
            simulado=self.simulado,
        )

    def marcar_entregado(self, momento: datetime | None = None) -> None:
        self._exigir_estado(EstadoComando.PENDIENTE, "entregar")
        self.estado = EstadoComando.ENTREGADO
        self.fecha_entrega = momento or ahora()

    def registrar_resultado(self, r: ResultadoEjecucion, momento: datetime | None = None) -> None:
        self._exigir_estado(EstadoComando.ENTREGADO, "registrar el resultado de")
        # Una acción simulada por diseño nunca queda como ejecutada, aunque el agente no lo informe.
        self.estado = EstadoComando.SIMULADO if r.exito and self.simulado else r.estado
        self.motivo_fallo = None if r.exito else (r.mensaje or "Sin detalle")
        self.fecha_resultado = momento or ahora()
        self.registrar_aviso(r.desenlace_aviso)

    def registrar_aviso(self, d: DesenlaceAviso | None) -> None:
        """CU08, postcondición: el aviso y la posible posposición quedan registrados."""
        if d is None:
            return
        if self.aviso is None:
            self.aviso = AvisoUsuario(desenlace=d)
        self.aviso.registrar_desenlace(DesenlaceAviso(d))

    def cancelar(self, momento: datetime | None = None) -> None:
        self._exigir_estado(EstadoComando.PENDIENTE, "cancelar")
        self.estado = EstadoComando.CANCELADO
        self.fecha_resultado = momento or ahora()

    def ha_expirado(self, momento: datetime) -> bool:
        if self.estado == EstadoComando.PENDIENTE:
            return momento - self.fecha_orden > VIGENCIA_PENDIENTE
        if self.estado == EstadoComando.ENTREGADO:
            return momento - (self.fecha_entrega or self.fecha_orden) > VIGENCIA_ENTREGADO
        return False

    def expirar(self, momento: datetime | None = None) -> None:
        if self.estado not in (EstadoComando.PENDIENTE, EstadoComando.ENTREGADO):
            raise TransicionInvalida(f"No se puede expirar una orden en estado {self.estado.value}.")
        self.estado = EstadoComando.EXPIRADO
        self.fecha_resultado = momento or ahora()

    def _exigir_estado(self, esperado: EstadoComando, accion: str) -> None:
        if self.estado != esperado:
            raise TransicionInvalida(
                f"No se puede {accion} una orden en estado {EstadoComando(self.estado).value}.")


class ComandoReinicioApagado(Comando):
    """RF08. Real en el agente (con la salvaguarda de solo ejecutar en una VM de pruebas)."""

    __mapper_args__ = {"polymorphic_identity": TipoAccion.REINICIAR_APAGAR.value}

    def __init__(self, modo: ModoApagado, **kw):
        super().__init__(modo=modo, simulado=False, **kw)

    def interrumpe_uso(self) -> bool:
        return True

    def parametros(self) -> dict[str, str]:
        return {"modo": ModoApagado(self.modo).value}

    def descripcion(self) -> str:
        return "Reinicio" if self.modo == ModoApagado.REINICIAR else "Apagado"


class ComandoFormateo(Comando):
    """RF11. Simulado en el prototipo; exige escribir el nombre exacto del equipo."""

    __mapper_args__ = {"polymorphic_identity": TipoAccion.FORMATEAR.value}

    def __init__(self, nombre_confirmado: str, **kw):
        super().__init__(nombre_confirmado=nombre_confirmado, simulado=True, **kw)

    def confirmacion_valida(self, e: Equipo) -> bool:
        return (self.nombre_confirmado or "") == e.nombre

    def interrumpe_uso(self) -> bool:
        return True

    def descripcion(self) -> str:
        return "Formateo (simulado)"


class ComandoInstalacionApp(Comando):
    """RF09. Real en el agente con winget; solo se pueden elegir aplicaciones del catálogo."""

    __mapper_args__ = {"polymorphic_identity": TipoAccion.INSTALAR_APP.value}

    aplicacion: Mapped[AplicacionAprobada | None] = relationship(lazy="joined")

    def __init__(self, aplicacion: AplicacionAprobada, **kw):
        super().__init__(aplicacion=aplicacion, simulado=False, **kw)

    def interrumpe_uso(self) -> bool:
        return False  # CU07 1b: la instalación es silenciosa y no ejecuta el paso 6 (aviso)

    def parametros(self) -> dict[str, str]:
        return {"identificadorWinget": self.aplicacion.identificador_winget, "nombre": self.aplicacion.nombre}

    def descripcion(self) -> str:
        return f"Instalación de {self.aplicacion.nombre}"[:60]


class ComandoActualizacionSO(Comando):
    """RF10. Simulado: el agente registra la orden y simula su ejecución sin modificar el equipo."""

    __mapper_args__ = {"polymorphic_identity": TipoAccion.ACTUALIZAR_SO.value}

    def __init__(self, **kw):
        super().__init__(simulado=True, **kw)

    def interrumpe_uso(self) -> bool:
        return True  # RF15 la nombra entre las acciones que requieren aviso

    def descripcion(self) -> str:
        return "Actualización del SO (simulada)"


class ComandoEscritorioRemoto(Comando):
    """RF12. Simulado: el agente acepta la sesión (inicio) y el técnico la termina (fin)."""

    __mapper_args__ = {"polymorphic_identity": TipoAccion.ESCRITORIO_REMOTO.value}

    def __init__(self, **kw):
        super().__init__(simulado=True, **kw)

    def interrumpe_uso(self) -> bool:
        return False

    def descripcion(self) -> str:
        return "Escritorio remoto (simulado)"

    def registrar_resultado(self, r: ResultadoEjecucion, momento: datetime | None = None) -> None:
        """Un resultado exitoso del agente marca el inicio de la sesión; la orden sigue en curso."""
        self._exigir_estado(EstadoComando.ENTREGADO, "registrar el resultado de")
        if self.inicio_sesion is not None:
            raise TransicionInvalida("La sesión ya fue aceptada por el equipo.")
        if not r.exito:
            super().registrar_resultado(r, momento)
            return
        self.inicio_sesion = momento or ahora()

    def sesion_activa(self) -> bool:
        return self.estado == EstadoComando.ENTREGADO and self.inicio_sesion is not None

    def terminar_sesion(self, momento: datetime | None = None) -> None:
        if not self.sesion_activa():
            raise TransicionInvalida("La sesión no está activa: el equipo todavía no la aceptó o ya terminó.")
        self.estado = EstadoComando.SIMULADO if self.simulado else EstadoComando.EJECUTADO
        self.fecha_resultado = momento or ahora()
