# Oráculo de CP-50b: lista las aplicaciones como «Aplicaciones instaladas» de Windows, leyendo el
# registro con PowerShell (implementación independiente de la del agente).
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$rutas = @(
    'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
)
Get-ItemProperty -Path $rutas -ErrorAction SilentlyContinue |
    Where-Object { $_.DisplayName -and $_.SystemComponent -ne 1 -and -not $_.ParentKeyName -and
                   $_.ReleaseType -notin @('Update', 'Hotfix', 'Security Update') } |
    ForEach-Object { $_.DisplayName.Trim() } | Sort-Object -Unique
