"""NotificadorUsuario (L4) — RF15, CU08 (wireframe W3).

Antes de una acción que interrumpe el uso del equipo, el agente avisa al usuario
final con una cuenta regresiva de 5 minutos. El usuario puede ejecutarla de
inmediato o posponerla **una sola vez** 30 minutos; pasado ese plazo el aviso
vuelve a aparecer, ya sin la opción de posponer (CU08 2a). Si no hay una sesión
de usuario abierta, el aviso se omite (CU08 1a).

La lógica del aviso (este módulo) no depende de cómo se muestra. El «cómo» es un
PresentadorAviso intercambiable (patrón Estrategia, igual que los ejecutores):

* ``PresentadorVentana``: la ventana del wireframe W3 (tkinter), cuando el
  agente corre en la sesión del usuario.
* ``PresentadorMensajeWTS``: cuando el agente corre como servicio de Windows
  (sesión 0, sin escritorio), muestra el aviso en la sesión del usuario con
  ``WTSSendMessage``.
* ``PresentadorConsola``: registra el aviso y espera; para pruebas y equipos sin
  interfaz gráfica.
"""
import logging
import time
from abc import ABC, abstractmethod
from datetime import datetime, timedelta

from . import sesion_windows
from .modelo import DesenlaceAviso, OrdenComando

log = logging.getLogger("sentinela.agente")

SEGUNDOS_POSPOSICION = 30 * 60  # RF15: se puede posponer una sola vez por 30 minutos

TEXTOS = {"Reiniciar": "Su equipo se reiniciará", "Apagar": "Su equipo se apagará"}
TEXTOS_TIPO = {"ActualizarSO": "Se actualizará el sistema operativo de su equipo",
               "Formatear": "Su equipo se formateará", "InstalarApp": "Se instalará una aplicación en su equipo"}


def titulo_aviso(o: OrdenComando) -> str:
    """Texto del aviso en lenguaje simple (decisión D10 del L4)."""
    return TEXTOS.get(o.parametros.get("modo", ""), TEXTOS_TIPO.get(o.tipo.value, f"El área de TI ejecutará: {o.tipo.value}"))


class PresentadorAviso(ABC):
    @abstractmethod
    def presentar(self, titulo: str, segundos: int, permitir_posponer: bool) -> DesenlaceAviso:
        """Muestra el aviso y devuelve EJECUTAR_AHORA, CUENTA_TERMINADA o POSPUESTO (el usuario pidió posponer)."""


class PresentadorConsola(PresentadorAviso):
    def __init__(self, esperar=time.sleep):
        self._esperar = esperar

    def presentar(self, titulo: str, segundos: int, permitir_posponer: bool) -> DesenlaceAviso:
        log.warning("AVISO AL USUARIO: %s en %d s. Guarde su trabajo.", titulo, segundos)
        if segundos > 0:
            self._esperar(segundos)
        return DesenlaceAviso.CUENTA_TERMINADA


class PresentadorVentana(PresentadorAviso):
    """Ventana W3: acción, área que la ordena, cuenta regresiva y los botones «Ejecutar ahora» y
    «Posponer 30 minutos». Siempre visible y sin botón para cerrarla (no se puede ignorar)."""

    def presentar(self, titulo: str, segundos: int, permitir_posponer: bool) -> DesenlaceAviso:
        import tkinter as tk

        resultado = {"d": DesenlaceAviso.CUENTA_TERMINADA}
        fin = time.monotonic() + segundos
        raiz = tk.Tk()
        raiz.title("SentinelaTI — Aviso del área de TI")
        raiz.attributes("-topmost", True)
        raiz.resizable(False, False)
        raiz.protocol("WM_DELETE_WINDOW", lambda: None)
        raiz.configure(bg="white", padx=24, pady=18)
        hora = (datetime.now() + timedelta(seconds=segundos)).strftime("%H:%M")
        tk.Label(raiz, text="Aviso del área de TI", font=("Segoe UI", 10), fg="#1F6F78", bg="white").pack(anchor="w")
        tk.Label(raiz, text=titulo, font=("Segoe UI Semibold", 15), bg="white").pack(anchor="w", pady=(2, 8))
        reloj = tk.Label(raiz, font=("Segoe UI Semibold", 30), fg="#b02a2a", bg="white")
        reloj.pack()
        tk.Label(raiz, text=f"La acción se ejecutará a las {hora}. Guarde su trabajo y cierre los documentos abiertos.",
                 font=("Segoe UI", 10), bg="white", wraplength=380, justify="left").pack(anchor="w", pady=(6, 12))
        botones = tk.Frame(raiz, bg="white")
        botones.pack(fill="x")

        def elegir(d: DesenlaceAviso):
            resultado["d"] = d
            raiz.destroy()

        tk.Button(botones, text="Ejecutar ahora", width=16,
                  command=lambda: elegir(DesenlaceAviso.EJECUTAR_AHORA)).pack(side="left")
        posponer = tk.Button(botones, text="Posponer 30 minutos", width=20,
                             command=lambda: elegir(DesenlaceAviso.POSPUESTO))
        posponer.pack(side="right")
        if not permitir_posponer:
            posponer.configure(state="disabled", text="Ya se pospuso una vez")

        def tic():
            restante = max(0, int(round(fin - time.monotonic())))
            reloj.configure(text=f"{restante // 60:02d}:{restante % 60:02d}")
            if restante <= 0:
                raiz.destroy()
            else:
                raiz.after(250, tic)

        tic()
        raiz.mainloop()
        return resultado["d"]


class PresentadorMensajeWTS(PresentadorAviso):
    """Para el agente como servicio: un mensaje en la sesión activa con Sí = ejecutar ahora y
    No = posponer 30 minutos; si nadie responde, se cierra solo al terminar la cuenta regresiva."""

    def presentar(self, titulo: str, segundos: int, permitir_posponer: bool) -> DesenlaceAviso:
        hora = (datetime.now() + timedelta(seconds=segundos)).strftime("%H:%M")
        texto = f"{titulo} a las {hora} (en {max(1, round(segundos / 60))} minutos). Guarde su trabajo."
        if permitir_posponer:
            texto += "\n\n¿Ejecutar ahora?\nSí: se ejecuta de inmediato.\nNo: se pospone 30 minutos (una sola vez)."
        respuesta = sesion_windows.enviar_mensaje("SentinelaTI — Aviso del área de TI", texto, segundos,
                                                  preguntar=permitir_posponer)
        if respuesta == sesion_windows.ID_SI or respuesta == sesion_windows.ID_ACEPTAR:
            return DesenlaceAviso.EJECUTAR_AHORA
        if respuesta == sesion_windows.ID_NO:
            return DesenlaceAviso.POSPUESTO
        return DesenlaceAviso.CUENTA_TERMINADA


def crear_presentador() -> PresentadorAviso:
    """Elige cómo mostrar el aviso según dónde corre el agente."""
    if sesion_windows.es_servicio():
        return PresentadorMensajeWTS()
    try:
        import tkinter  # noqa: F401
        return PresentadorVentana()
    except ImportError:
        return PresentadorConsola()


class NotificadorUsuario:
    def __init__(self, segundos_aviso: int, esperar=time.sleep, presentador: PresentadorAviso | None = None,
                 hay_sesion=lambda: True, segundos_posposicion: int = SEGUNDOS_POSPOSICION):
        self.segundos_aviso = segundos_aviso
        self.segundos_posposicion = segundos_posposicion
        self._esperar = esperar
        self.presentador = presentador or PresentadorConsola(esperar)
        self._hay_sesion = hay_sesion

    @classmethod
    def para_este_equipo(cls, segundos_aviso: int) -> "NotificadorUsuario":
        return cls(segundos_aviso, presentador=crear_presentador(), hay_sesion=sesion_windows.hay_sesion_interactiva)

    def mostrar_aviso(self, o: OrdenComando) -> DesenlaceAviso:
        """CU08 completo: devuelve el desenlace que se informa al servidor junto con el resultado."""
        if not self._hay_sesion():  # CU08 1a
            log.info("No hay una sesión de usuario abierta: se omite el aviso.")
            return DesenlaceAviso.SIN_SESION_ABIERTA
        titulo = titulo_aviso(o)
        desenlace = self.presentador.presentar(titulo, self.segundos_aviso, permitir_posponer=True)
        if desenlace is not DesenlaceAviso.POSPUESTO:
            return desenlace
        # CU08 2a: se registra la posposición y el aviso vuelve pasado el plazo, ya sin poder posponer.
        log.info("El usuario pospuso la acción %d minutos.", self.segundos_posposicion // 60)
        self._esperar(self.segundos_posposicion)
        self.presentador.presentar(titulo, self.segundos_aviso, permitir_posponer=False)
        return DesenlaceAviso.POSPUESTO

    def mostrar_icono_bandeja(self) -> None:
        """RNF11: el ícono lo muestra el proceso de bandeja (``python -m sentinela_agente.bandeja``)."""
        log.info("SentinelaTI activo: recolecta CPU, RAM, disco, temperatura, horas encendido, inventario y "
                 "estado de las actualizaciones (RNF05, RNF11).")
