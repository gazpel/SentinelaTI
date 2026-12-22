"""Espera creciente entre reintentos: 5, 10, 20… segundos hasta un máximo.

La parte al azar evita que todos los equipos del parque reintenten a la vez cuando el servidor vuelve.
"""
import random


class EsperaCreciente:
    def __init__(self, inicial: float = 5, maxima: float = 300, azar=random.random):
        self.inicial = inicial
        self.maxima = maxima
        self._azar = azar
        self._intentos = 0

    def siguiente(self) -> float:
        base = min(self.maxima, self.inicial * 2 ** min(self._intentos, 20))
        self._intentos += 1
        return base * (0.5 + 0.5 * self._azar())

    def reiniciar(self) -> None:
        self._intentos = 0
