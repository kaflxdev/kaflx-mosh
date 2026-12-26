# KAFLX MOSH installer
# Installs into %LOCALAPPDATA%\KAFLX-Mosh with its own small Python (nothing is installed system-wide).
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'          # makes downloads much faster in Windows PowerShell
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$App = Join-Path $env:LOCALAPPDATA 'KAFLX-Mosh'
# OBS's Lua can't write to folders with non-English letters in the path (e.g. a user name with special letters)
if ($App -match '[^\x00-\x7F]') { $App = Join-Path $env:PUBLIC 'KAFLX-Mosh' }
$Src = (Resolve-Path (Join-Path $PSScriptRoot '..\app')).Path
$Py  = Join-Path $App 'python'
$PyVersions = @('3.12.10', '3.12.8')
$DskPage = 'https://obsproject.com/forum/resources/downstream-keyer.1254/'

function Step($t) { Write-Host ''; Write-Host "==> $t" -ForegroundColor Cyan }
function Ok($t)   { Write-Host "    $t" -ForegroundColor Green }
function Warn($t) { Write-Host "    $t" -ForegroundColor Yellow }
function Fail($t) {
    Write-Host ''
    Write-Host "ERROR: $t" -ForegroundColor Red
    Write-Host 'Nothing on your PC outside the KAFLX-Mosh folder was changed. You can run install.bat again.'
    exit 1
}

try {
    # --- OBS must be closed (the script and plugins are loaded when OBS starts)
    while (Get-Process -Name obs64, obs32 -ErrorAction SilentlyContinue) {
        Warn 'OBS is open. Please close OBS, then press Enter.'
        [void](Read-Host)
    }
    # --- stop an engine that is still running (update / reinstall)
    Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*kaflx_mosh.py*' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

    Step "Copying KAFLX MOSH to $App"
    New-Item -ItemType Directory -Force -Path $App | Out-Null
    foreach ($f in 'kaflx_mosh.py', 'kaflx_mosh.lua', 'requirements.txt') {
        Copy-Item -Path (Join-Path $Src $f) -Destination $App -Force
    }
    Ok 'done'

    # --- private Python (embeddable package from python.org)
    if (-not (Test-Path (Join-Path $Py 'python.exe'))) {
        $zip = Join-Path $env:TEMP 'kaflx-mosh-python.zip'
        $got = $false
        foreach ($v in $PyVersions) {
            Step "Downloading Python $v (private copy, ~11 MB)"
            try {
                Invoke-WebRequest -Uri "https://www.python.org/ftp/python/$v/python-$v-embed-amd64.zip" -OutFile $zip -UseBasicParsing
                $got = $true; break
            } catch { Warn "could not download $v, trying another version" }
        }
        if (-not $got) { Fail 'Could not download Python. Check your internet connection.' }
        Expand-Archive -Path $zip -DestinationPath $Py -Force
        Remove-Item $zip -Force
        # allow installed packages (site-packages) in the embeddable Python
        $pth = Get-ChildItem -Path $Py -Filter 'python*._pth' | Select-Object -First 1
        (Get-Content $pth.FullName) -replace '^#\s*import site', 'import site' | Set-Content -Path $pth.FullName -Encoding ASCII
        Step 'Installing pip'
        Invoke-WebRequest -Uri 'https://bootstrap.pypa.io/get-pip.py' -OutFile (Join-Path $Py 'get-pip.py') -UseBasicParsing
        & (Join-Path $Py 'python.exe') (Join-Path $Py 'get-pip.py') --no-warn-script-location --disable-pip-version-check
        if ($LASTEXITCODE -ne 0) { Fail 'pip could not be installed.' }
        Ok 'done'
    } else {
        Step 'Python already installed (keeping it)'
    }

    Step 'Installing packages (av, numpy, soundcard, websocket-client) - this can take a minute'
    & (Join-Path $Py 'python.exe') -m pip install --no-warn-script-location --disable-pip-version-check -r (Join-Path $App 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { Fail 'Packages could not be installed (see the messages above).' }
    & (Join-Path $Py 'python.exe') -c "import av, numpy, websocket, soundcard; print('    packages OK')"
    if ($LASTEXITCODE -ne 0) { Fail 'Packages are installed but cannot be loaded.' }

    # --- Downstream Keyer plugin (shows the effect layer on top of the stream)
    Step 'Checking the Downstream Keyer plugin'
    $obsDir = $null
    try { $obsDir = (Get-ItemProperty -Path 'HKLM:\SOFTWARE\OBS Studio' -ErrorAction Stop).'(default)' } catch {}
    $places = @(
        (Join-Path $env:ProgramFiles 'obs-studio\obs-plugins\64bit\downstream-keyer.dll'),
        (Join-Path $env:ProgramData 'obs-studio\plugins\downstream-keyer\bin\64bit\downstream-keyer.dll')
    )
    if ($obsDir) { $places += (Join-Path $obsDir 'obs-plugins\64bit\downstream-keyer.dll') }
    if ($places | Where-Object { Test-Path $_ }) {
        Ok 'found'
    } else {
        Warn 'not found - it is required.'
        $started = $false
        try {
            $rel = Invoke-RestMethod -Uri 'https://api.github.com/repos/exeldro/obs-downstream-keyer/releases/latest' -Headers @{ 'User-Agent' = 'kaflx-mosh-installer' }
            $asset = $rel.assets | Where-Object { $_.name -match 'windows' -and $_.name -match '\.exe$' } | Select-Object -First 1
            if ($asset) {
                $exe = Join-Path $env:TEMP $asset.name
                Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $exe -UseBasicParsing
                Write-Host '    Starting the Downstream Keyer installer: click Next until it finishes.'
                Start-Process -FilePath $exe -Wait
                $started = $true
            }
        } catch {}
        if (-not $started) {
            Start-Process $DskPage
            Warn 'Download and install "Downstream Keyer" from the page that just opened (Windows installer).'
        }
    }

    # --- done
    $lua = Join-Path $App 'kaflx_mosh.lua'
    try { Set-Clipboard -Value $lua } catch {}
    Write-Host ''
    Write-Host 'KAFLX MOSH is installed.' -ForegroundColor Green
    Write-Host ''
    Write-Host 'Last steps in OBS:'
    Write-Host '  1. Open OBS > Tools > Scripts > click "+"'
    Write-Host '  2. Paste this into the file name box and press Enter (it is already copied):'
    Write-Host "       $lua" -ForegroundColor White
    Write-Host '  3. In the script window: pick your effect scene, press "Set up / repair".'
    Write-Host '  4. Virtual Camera settings (gear next to Start Virtual Camera):'
    Write-Host '       Output Type = Scene, then choose the same effect scene.'
    Write-Host '  5. Settings > Hotkeys > search "KAFLX" and pick your keys.'
    Write-Host ''
    Write-Host 'The README has pictures and troubleshooting.'
} catch {
    Fail $_.Exception.Message
}
