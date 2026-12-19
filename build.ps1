# Baut das Programm "Lokaler Agent" als eigenständigen Ordner mit LokalerAgent.exe.
#
#   .\build.ps1                 -> baut nach dist\LokalerAgent\
#   .\build.ps1 -Installieren   -> baut und installiert nach %LOCALAPPDATA%\Programs\LokalerAgent
#                                  (+ Verknüpfung im Startmenü und auf dem Desktop)
#
# Benutzerdaten (Einstellungen, Chats, Wissen) liegen unverändert in %APPDATA%\LokalerAgent.
# Beim Aktualisieren bleiben eigene oder geänderte Skills im Programmordner erhalten.
param([switch]$Installieren)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$py = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    python -m venv .venv
    & $py -m pip install -r requirements.txt
}
& $py -m pip install -q pyinstaller
if ($LASTEXITCODE) { throw "pip install pyinstaller fehlgeschlagen" }

& $py -m PyInstaller --noconfirm --clean --windowed --name LokalerAgent `
    --icon assets\icon.ico --add-data "assets;assets" `
    --collect-all faster_whisper --collect-all ctranslate2 --collect-all uiautomation `
    --collect-binaries onnxruntime `
    main.py
if ($LASTEXITCODE) { throw "PyInstaller fehlgeschlagen" }

$dist = "dist\LokalerAgent"
New-Item -ItemType Directory -Force "$dist\skills" | Out-Null
Copy-Item skills\* "$dist\skills" -Recurse -Force
Copy-Item README.md $dist -Force
Write-Host "Fertig: $PSScriptRoot\$dist\LokalerAgent.exe" -ForegroundColor Green

if (-not $Installieren) { return }

$ziel = Join-Path $env:LOCALAPPDATA "Programs\LokalerAgent"
if (Get-Process LokalerAgent -ErrorAction SilentlyContinue) {
    throw "Lokaler Agent läuft noch - bitte erst schließen."
}
New-Item -ItemType Directory -Force $ziel | Out-Null
# Programmdateien ersetzen, Skills nur ergänzen (eigene Änderungen bleiben)
if (Test-Path "$ziel\_internal") { Remove-Item "$ziel\_internal" -Recurse -Force }
Copy-Item "$dist\_internal" $ziel -Recurse -Force
Copy-Item "$dist\LokalerAgent.exe", "$dist\README.md" $ziel -Force
New-Item -ItemType Directory -Force "$ziel\skills" | Out-Null
Get-ChildItem "$dist\skills" -Recurse -File | ForEach-Object {
    $rel = $_.FullName.Substring((Resolve-Path "$dist\skills").Path.Length + 1)
    $t = Join-Path "$ziel\skills" $rel
    if (-not (Test-Path $t)) {
        New-Item -ItemType Directory -Force (Split-Path $t) | Out-Null
        Copy-Item $_.FullName $t
    }
}

$shell = New-Object -ComObject WScript.Shell
foreach ($ort in @([Environment]::GetFolderPath("Programs"), [Environment]::GetFolderPath("Desktop"))) {
    $lnk = $shell.CreateShortcut((Join-Path $ort "Lokaler Agent.lnk"))
    $lnk.TargetPath = "$ziel\LokalerAgent.exe"
    $lnk.WorkingDirectory = $ziel
    $lnk.IconLocation = "$ziel\LokalerAgent.exe,0"
    $lnk.Save()
}
Write-Host "Installiert: $ziel (Verknüpfungen im Startmenü und auf dem Desktop)" -ForegroundColor Green
