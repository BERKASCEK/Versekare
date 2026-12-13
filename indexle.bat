@echo off
rem Versekare photo indexing; the window stays open on errors.
cd /d "%~dp0"
.\.venv\Scripts\python.exe scripts\index_photos.py %*
echo.
echo Done. You can close this window.
pause
