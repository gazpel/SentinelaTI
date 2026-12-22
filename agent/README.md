# SentinelaTI — Agente para Windows 10/11

Recolecta CPU, RAM, discos, temperatura y horas encendido cada 5 minutos (RF02), el inventario de hardware y
aplicaciones (RF03) y el estado de Windows Update (RF04) cada 24 horas. Envía todo a la API con una cola local para
cuando no hay red (RNF04), consulta las órdenes remotas cada 60 s y las ejecuta (RF08–RF12), avisando antes al
usuario cuando la acción interrumpe su trabajo (RF15).

| Módulo | Clase del diseño (L6) |
|---|---|
| `agente.py` | `AgenteSentinela` (ciclos de reporte, diario y de órdenes) |
| `recolectores.py` | `RecolectorMetricas`, `RecolectorInventario`, `RecolectorActualizaciones` |
| `cola_local.py` | `ColaLocalLecturas` (SQLite, ≥ 72 h) |
| `espera.py` | `EsperaCreciente` (tiempo entre reintentos) |
| `cliente_api.py` | `ClienteAPI` (HTTPS con el certificado de la organización) |
| `ejecutores.py` | `EjecutorAccion`, `EjecutorReinicioApagado`, `EjecutorInstalacion` (winget), `EjecutorSimulado` — patrón Estrategia |
| `notificador.py` | `NotificadorUsuario` y `PresentadorAviso` (ventana, mensaje de servicio o consola) — patrón Estrategia |
| `decision_aviso.py` | `DecisionAviso`: bloqueo inicial de los botones y confirmación de «Ejecutar ahora» |
| `ventana_aviso.py` | Ventana W3 del aviso, en un proceso propio con controles nativos de Windows |
| `almacen_token.py` | `AlmacenToken` (token cifrado con DPAPI en `token_agente.dat`) |
| `sesion_windows.py` | Sesión interactiva y mensajes a la sesión del usuario (WTS) |
| `servicio_windows.py` | `ServicioSentinela`: el agente como servicio de Windows (RNF02) |
| `bandeja.py` | Ícono permanente en la bandeja con la descripción de los datos recolectados (RNF11) |

## Ejecutar

Con la API corriendo (ver `backend/README.md`), desde `agent/`:

```powershell
..\.venv\Scripts\python -m sentinela_agente --servidor http://localhost:8000 --codigo SENTINELA-DEMO-2026
```

Opciones útiles: `--una-vez` (un ciclo de reporte, el ciclo diario y una consulta de órdenes), `--intervalo 1`
(minutos entre lecturas, 1–60), `--aviso 10` y `--posposicion 20` (segundos del aviso y de la posposición; en
producción 300 y 1800), `--sin-bandeja`, `--datos <carpeta>` (token y cola local; por defecto `%PROGRAMDATA%\SentinelaTI`).

Con HTTPS y un certificado propio de la organización: `$env:SENTINELA_CERTIFICADO_SERVIDOR = "C:\ruta\servidor.pem"`.

### Como servicio de Windows (RNF02)

En una consola de administrador:

```powershell
.\instalar_servicio.ps1 -Servidor https://sentinela.organizacion.cl -Codigo <código de enrolamiento>
```

Registra el servicio `SentinelaTIAgente` (LocalSystem, inicio automático). El ícono de bandeja se inicia en cada
sesión con `pythonw -m sentinela_agente.bandeja`.

### Cuando algo falla

- Cada lectura se guarda en la cola local antes de enviarse y se borra solo cuando el servidor la acepta o la rechaza
  por inválida (400, 413 o 422). Ante un corte de red o cualquier otro error del servidor se conserva y se reintenta con
  esperas de 5 s a 5 min.
- Si el equipo arranca sin red, el agente reintenta el enrolamiento hasta lograrlo.
- Si el reloj del equipo difiere más de 1 minuto del servidor, corrige la hora de las lecturas con la del servidor.
- Si el agente termina de forma inesperada, el servicio también termina y Windows lo reinicia. El motivo queda en
  `%PROGRAMDATA%\SentinelaTI\agente.log`.

### Modo seguro

Por defecto el agente **no** reinicia, apaga ni instala: registra el comando que habría ejecutado y la orden queda como
«Simulado» en el panel y en la bitácora. Para que la acción sea real, **solo en la VM de pruebas**:

```powershell
$env:SENTINELA_ACCIONES_REALES = "1"
```

## Pruebas

```powershell
..\.venv\Scripts\python -m pytest
```

116 pruebas (CP-29 a CP-33, CP-47 a CP-57, confiabilidad y clics accidentales). La API se simula con `httpx.MockTransport`; las pruebas marcadas
`windows` leen el equipo real (inventario contra un oráculo de PowerShell, Windows Update, DPAPI, la ventana del aviso
y el ícono de bandeja). Las pruebas de integración y de sistema están en `integracion/` y `sistema/`; el plan completo
está en `docs/L6`.

Cuatro pruebas abren el aviso en el escritorio: no uses el mouse ni el teclado mientras corren. Para omitirlas,
`python -m pytest -m "not ventanas"`.
