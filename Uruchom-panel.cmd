@echo off
cd /d "%~dp0"
if exist ".runtime\gotowe.txt" goto portable
if exist ".venv\Scripts\python.exe" if exist ".venv\tessdata\pol.traineddata" goto developer

echo Pierwsze uruchomienie wymaga polaczenia z internetem.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\setup-windows.ps1"
if errorlevel 1 goto failed

:portable
".runtime\python.exe" -X utf8 app.py --open %*
if errorlevel 1 goto failed
exit /b 0

:developer
".venv\Scripts\python.exe" -X utf8 app.py --open %*
if errorlevel 1 goto failed
exit /b 0

:failed
echo Szczegoly instalacji sa w README.md.
pause
exit /b 1
