"""ClienteAPI (L4) — única puerta de salida del agente hacia el servidor (HTTPS saliente, D1/D2)."""
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import httpx

from .modelo import DatosEquipo, EstadoActualizacionSO, Inventario, Lectura, OrdenComando, ResultadoEjecucion


class ErrorRed(Exception):
    """El servidor no respondió: la lectura se guarda en la cola local (excepción 2a de CU02)."""


class TokenRechazado(Exception):
    """401: el token fue revocado o no es válido → hay que volver a enrolar (excepción 3a de CU02)."""


class ErrorServidor(Exception):
    """El servidor rechazó la petición por otro motivo (4xx/5xx)."""

    def __init__(self, mensaje: str, codigo: int | None = None):
        super().__init__(mensaje)
        self.codigo = codigo

    @property
    def es_definitivo(self) -> bool:
        """Los datos son inválidos y reenviarlos daría lo mismo. Todo lo demás (5xx, 429, un proxy mal
        configurado…) se considera pasajero: los datos se conservan y se reintenta."""
        return self.codigo in (400, 413, 422)


# La cabecera Date tiene resolución de 1 s y la red agrega demora: las diferencias menores se ignoran.
DESFASE_MINIMO = timedelta(seconds=60)


class ClienteAPI:
    def __init__(self, url_servidor: str, token: str | None = None, timeout: float = 15.0,
                 transporte: httpx.BaseTransport | None = None, verificar: bool | str = True):
        """``verificar``: True (CA del sistema) o la ruta del certificado del servidor (RNF01, HTTPS con
        un certificado propio de la organización)."""
        self.token = token
        # Hora del servidor menos hora local; None mientras el servidor no haya respondido.
        self.desfase_reloj: timedelta | None = None
        self._http = httpx.Client(base_url=url_servidor.rstrip("/"), timeout=timeout, transport=transporte,
                                  verify=verificar)

    def sincronizar_reloj(self) -> None:
        """Consulta al servidor solo para conocer su hora (cabecera Date de la respuesta)."""
        try:
            self._enviar("GET", "/api/salud", autenticado=False)
        except (ErrorServidor, TokenRechazado):
            pass  # cualquier respuesta trae la hora

    def post_enrolamiento(self, codigo: str, datos: DatosEquipo) -> tuple[str, int]:
        """Devuelve (token, intervalo de reporte en minutos que indica el servidor)."""
        r = self._enviar("POST", "/api/agente/enrolamiento", json={"codigo": codigo, **datos.a_json()},
                         autenticado=False)
        cuerpo = r.json()
        self.token = cuerpo["token"]
        return cuerpo["token"], cuerpo["intervaloReporteMin"]

    def post_lectura(self, l: Lectura) -> bool:
        self._enviar("POST", "/api/agente/lecturas", json=l.a_json())
        return True

    def post_inventario(self, i: Inventario) -> bool:
        """RF03 (L6)."""
        self._enviar("POST", "/api/agente/inventario", json=i.a_json())
        return True

    def post_estado_so(self, e: EstadoActualizacionSO) -> bool:
        """RF04 (L6)."""
        self._enviar("POST", "/api/agente/estado-so", json=e.a_json())
        return True

    def get_comandos_pendientes(self) -> list[OrdenComando]:
        r = self._enviar("GET", "/api/agente/comandos/pendientes")
        return [OrdenComando.desde_json(o) for o in r.json()]

    def post_resultado(self, id_comando: str, r: ResultadoEjecucion) -> bool:
        self._enviar("POST", f"/api/agente/comandos/{id_comando}/resultado", json=r.a_json())
        return True

    def _enviar(self, metodo: str, ruta: str, json: dict | None = None, autenticado: bool = True) -> httpx.Response:
        cabeceras = {"Authorization": f"Bearer {self.token}"} if autenticado and self.token else {}
        try:
            respuesta = self._http.request(metodo, ruta, json=json, headers=cabeceras)
        except httpx.TransportError as error:
            raise ErrorRed(str(error)) from error
        self._medir_desfase(respuesta)
        if respuesta.status_code == 401:
            raise TokenRechazado(respuesta.text)
        if respuesta.status_code >= 400:
            raise ErrorServidor(f"{respuesta.status_code}: {respuesta.text[:300]}", respuesta.status_code)
        return respuesta

    def _medir_desfase(self, respuesta: httpx.Response) -> None:
        try:
            hora_servidor = parsedate_to_datetime(respuesta.headers["Date"])
            desfase = hora_servidor - datetime.now(timezone.utc)
        except (KeyError, TypeError, ValueError):  # sin cabecera Date o ilegible
            return
        self.desfase_reloj = desfase if abs(desfase) > DESFASE_MINIMO else timedelta(0)

    def cerrar(self) -> None:
        self._http.close()
