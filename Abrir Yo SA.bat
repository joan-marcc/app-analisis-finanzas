@echo off
chcp 65001 >nul
title Yo, S.A.
cd /d "%~dp0"

rem El lanzador "py" viene con el Python de python.org; "python" con el de Microsoft Store
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 (
  py -3 -m yosa %*
  goto fin
)
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 (
  python -m yosa %*
  goto fin
)

echo.
echo   Falta Python 3.10 o posterior. Es gratis y solo hay que instalarlo una vez.
echo.
echo   1. Se va a abrir la pagina de descarga.
echo   2. Instala Python y marca la casilla "Add python.exe to PATH".
echo   3. Vuelve a abrir este archivo.
echo.
start "" https://www.python.org/downloads/
pause
exit /b 1

:fin
if errorlevel 1 pause
