@echo off
rem Start the Versekare server in the background.
cd /d "%~dp0"
if not exist logs mkdir logs
start "Versekare" /min cmd /c ""%~dp0.venv\Scripts\python.exe" "%~dp0scripts\run.py" >> "%~dp0logs\server.log" 2>&1"
