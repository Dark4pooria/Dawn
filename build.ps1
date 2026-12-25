# Builds the Dawn folder with Dawn.exe in it. installer\build.ps1 then makes DawnSetup.exe from it.
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$work = Join-Path $env:TEMP 'dawn-build'
if (Test-Path $work) { Remove-Item $work -Recurse -Force }

& $python "$root\make_icon.py"
if ($LASTEXITCODE) { throw 'Drawing the icon failed.' }
& $python -m PyInstaller "$root\app.py" --noconfirm --clean --log-level WARN --onedir --windowed --name Dawn --icon "$root\icon.ico" `
    --add-data "$root\ui;ui" --contents-directory lib --exclude-module tkinter --exclude-module unittest `
    --distpath "$work\dist" --workpath "$work\work" --specpath $work
if ($LASTEXITCODE) { throw 'Building failed.' }

if (Test-Path "$root\Dawn") { Remove-Item "$root\Dawn" -Recurse -Force }
Move-Item "$work\dist\Dawn" "$root\Dawn"
Remove-Item $work -Recurse -Force
"Built Dawn\Dawn.exe"
