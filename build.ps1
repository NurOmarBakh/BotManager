# Builds dist\BotManager.exe (single file, no console window).
# ASCII only: Windows PowerShell 5.1 misreads UTF-8 files without BOM.
Set-Location $PSScriptRoot
py -3.13 -m pip install --quiet --disable-pip-version-check pyinstaller psutil pystray pillow
New-Item -ItemType Directory -Force build | Out-Null
py -3.13 -c "import tray; tray.make_icon(True, 256).save('build/icon.ico', sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(256,256)])"
py -3.13 -m PyInstaller --noconfirm --onefile --windowed --name BotManager `
    --icon "$PSScriptRoot\build\icon.ico" --add-data "$PSScriptRoot\assets\icon.png;assets" --hidden-import pystray._win32 --exclude-module numpy --exclude-module setuptools `
    --distpath dist --workpath build --specpath build app.py
if ($LASTEXITCODE -ne 0) { Write-Output "Build failed"; exit 1 }
Write-Output "Done: $PSScriptRoot\dist\BotManager.exe"
