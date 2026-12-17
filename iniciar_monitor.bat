@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Instalando/atualizando o necessario (so demora na primeira vez)...
python -m pip install --quiet --upgrade requests curl_cffi plyer
echo.
python monitor.py --loop
pause
