# KAFLX MOSH uninstaller: removes %LOCALAPPDATA%\KAFLX-Mosh (program + its private Python)
$ErrorActionPreference = 'Stop'
$App = Join-Path $env:LOCALAPPDATA 'KAFLX-Mosh'
if (-not (Test-Path $App)) { $App = Join-Path $env:PUBLIC 'KAFLX-Mosh' }
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*kaflx_mosh.py*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
if (Test-Path $App) {
    Remove-Item -Path $App -Recurse -Force
    Write-Host "Removed $App" -ForegroundColor Green
} else {
    Write-Host 'KAFLX MOSH is not installed.'
}
Write-Host ''
Write-Host 'In OBS: Tools > Scripts > select kaflx_mosh.lua > click "-" to remove the script.'
Write-Host 'Optional: delete the "MOSH ..." sources and the "MOSH LAYER" scene, and the "KAFLX MOSH" Downstream Keyer tab.'
