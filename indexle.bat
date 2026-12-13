@echo off
rem Versekare fotoğraf indeksleme; pencere hata olsa da açık kalır.
cd /d "%~dp0"
.\.venv\Scripts\python.exe scripts\index_photos.py %*
echo.
echo Bitti. Bu pencereyi kapatabilirsin.
pause
