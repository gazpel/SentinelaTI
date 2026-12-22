"""Qué significa cada clic en el aviso (RF15), sin depender de cómo se dibuja la ventana.

El aviso aparece de improviso mientras la persona trabaja, así que un clic que iba dirigido a otra
ventana puede caer sobre un botón. Por eso los botones parten bloqueados y «Ejecutar ahora», que no se
puede deshacer, exige una confirmación. La confirmación queda en el lado opuesto: un doble clic cae
sobre «Volver».
"""
from .modelo import DesenlaceAviso

TEXTO_EJECUTAR = "Ejecutar ahora"
TEXTO_POSPONER = "Posponer 30 minutos"
TEXTO_YA_POSPUESTO = "Ya se pospuso una vez"
TEXTO_VOLVER = "Volver"
TEXTO_CONFIRMAR = "Sí, ejecutar ahora"

SEGUNDOS_BLOQUEO = 3.0
SEGUNDOS_BLOQUEO_CONFIRMACION = 1.0


class DecisionAviso:
    def __init__(self, permitir_posponer: bool, ahora: float, bloqueo: float = SEGUNDOS_BLOQUEO):
        self.permitir_posponer = permitir_posponer
        self.confirmando = False
        self._bloqueado_hasta = ahora + bloqueo

    def botones(self, ahora: float) -> tuple[tuple[str, bool], tuple[str, bool]]:
        """(texto, habilitado) del botón izquierdo y del derecho."""
        libre = ahora >= self._bloqueado_hasta
        if self.confirmando:
            return (TEXTO_VOLVER, True), (TEXTO_CONFIRMAR, libre)
        return ((TEXTO_EJECUTAR, libre),
                (TEXTO_POSPONER, libre) if self.permitir_posponer else (TEXTO_YA_POSPUESTO, False))

    def pulsar(self, izquierdo: bool, ahora: float) -> DesenlaceAviso | None:
        """Devuelve la decisión tomada, o None si el aviso debe seguir abierto."""
        texto, habilitado = self.botones(ahora)[0 if izquierdo else 1]
        if not habilitado:
            return None
        if texto == TEXTO_CONFIRMAR:
            return DesenlaceAviso.EJECUTAR_AHORA
        if texto == TEXTO_POSPONER:
            return DesenlaceAviso.POSPUESTO
        self.confirmando = texto == TEXTO_EJECUTAR
        if self.confirmando:
            self._bloqueado_hasta = ahora + SEGUNDOS_BLOQUEO_CONFIRMACION
        return None
