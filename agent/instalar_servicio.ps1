# Instala el agente de SentinelaTI como servicio de Windows (RNF02). Ejecutar como administrador:
#
#   powershell -ExecutionPolicy Bypass -File agent\instalar_servicio.ps1 -Servidor https://sentinela.ejemplo.cl -Codigo SENTINELA-DEMO-2026
#
# Qué hace:
#   1. Define la configuración del agente como variables de entorno del sistema.
#   2. Registra el servicio «SentinelaTIAgente» con inicio automático (cuenta LocalSystem).
#   3. Restringe la carpeta de datos (token cifrado y cola local) a SYSTEM y Administradores.
#   4. Registra el ícono de la bandeja (RNF11) para que se inicie al iniciar sesión cualquier usuario.
#   5. Inicia el servicio.
# Para desinstalar: -Desinstalar
param(
    [string]$Servidor = "http://localhost:8000",
    [string]$Codigo = "",
    [string]$Python = "",
    [switch]$Desinstalar
)
$ErrorActionPreference = "Stop"

$esAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $esAdmin) { throw "Ejecute este script como administrador." }

$agente = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Python) { $Python = Join-Path (Split-Path -Parent $agente) ".venv\Scripts\python.exe" }
$pythonw = Join-Path (Split-Path -Parent $Python) "pythonw.exe"
$modulo = Join-Path $agente "sentinela_agente\servicio_windows.py"
$datos = Join-Path $env:ProgramData "SentinelaTI"
$claveRun = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run"

if ($Desinstalar) {
    & $Python $modulo stop 2>$null
    & $Python $modulo remove
    Remove-ItemProperty -Path $claveRun -Name "SentinelaTIBandeja" -ErrorAction SilentlyContinue
    Write-Host "Servicio desinstalado. La carpeta $datos se conserva (contiene la cola local)."
    return
}

if (-not $Codigo) { throw "Indique el código de enrolamiento con -Codigo." }
[Environment]::SetEnvironmentVariable("SENTINELA_SERVIDOR", $Servidor, "Machine")
[Environment]::SetEnvironmentVariable("SENTINELA_CODIGO_ENROLAMIENTO", $Codigo, "Machine")
[Environment]::SetEnvironmentVariable("SENTINELA_DATOS", $datos, "Machine")

# pywin32 necesita copiar sus DLL junto a pythonservice.exe una vez por instalación de Python.
& $Python -m pywin32_postinstall -install -quiet 2>$null
& $Python $modulo --startup auto install
# Si el agente cae, Windows lo reinicia tras 1, 1 y 5 minutos; el contador vuelve a cero cada 24 h.
sc.exe failure SentinelaTIAgente reset= 86400 actions= restart/60000/restart/60000/restart/300000 | Out-Null

New-Item -ItemType Directory -Force $datos | Out-Null
# Solo SYSTEM y Administradores: una cuenta estándar no puede leer el token ni borrar la cola (RNF02).
icacls $datos /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" | Out-Null

Set-ItemProperty -Path $claveRun -Name "SentinelaTIBandeja" -Value "`"$pythonw`" -m sentinela_agente.bandeja"
# El ícono se ejecuta desde la carpeta del agente para encontrar el paquete.
[Environment]::SetEnvironmentVariable("PYTHONPATH", $agente, "Machine")

& $Python $modulo start
Get-Service SentinelaTIAgente | Format-Table Name, Status, StartType
