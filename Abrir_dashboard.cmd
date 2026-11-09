@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Execute primeiro Instalar_dashboard.cmd
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m icv_geo.dashboard.app
pause
