@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if errorlevel 1 goto failure
".venv\Scripts\python.exe" -m pip install -e ".[dashboard,dev]"
if errorlevel 1 goto failure
echo Instalacao concluida. Abra Abrir_dashboard.cmd
pause
exit /b 0
:failure
echo Instalacao nao concluida. Confira a mensagem acima.
pause
exit /b 1
