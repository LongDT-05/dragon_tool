$ErrorActionPreference = "Stop"
python -m PyInstaller --noconfirm --onedir --windowed --name DaoRong_tool --icon=app_icon.ico --collect-all customtkinter --collect-all rapidocr_onnxruntime --exclude-module matplotlib --exclude-module scipy --exclude-module pandas --exclude-module pytest --exclude-module IPython --exclude-module PyQt5 --exclude-module PySide6 main.py
if ($LASTEXITCODE) { exit $LASTEXITCODE }
python -m PyInstaller --noconfirm --onefile --windowed --name UpdateAgent --distpath dist/DaoRong_tool/_internal update_agent.py
if ($LASTEXITCODE) { exit $LASTEXITCODE }
Copy-Item config.json dist\DaoRong_tool\config.json -Force
Copy-Item dragons_db.json dist\DaoRong_tool\dragons_db.json -Force
Copy-Item app_icon.ico dist\DaoRong_tool\app_icon.ico -Force
Copy-Item app_icon.png dist\DaoRong_tool\app_icon.png -Force
Copy-Item -Recurse -Force templates dist\DaoRong_tool\templates
if (Test-Path "models") { Copy-Item -Path "models" -Destination "dist\DaoRong_tool\models" -Recurse -Force }

$app = Start-Process -FilePath "dist\DaoRong_tool\DaoRong_tool.exe" -ArgumentList "--smoke-test" -PassThru -WindowStyle Hidden
if (-not $app.WaitForExit(90000) -or $app.ExitCode -ne 0) { throw "Packaged UI failed" }

python tests/verify_packaged_update.py dist/DaoRong_tool
if ($LASTEXITCODE) { exit $LASTEXITCODE }
