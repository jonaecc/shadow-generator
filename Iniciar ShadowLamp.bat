@echo off
setlocal
cd /d "%~dp0"
title ShadowLamp

rem ============================================================
rem  Inicia ShadowLamp. Abre la interfaz en el navegador.
rem  1) Si hay un ejecutable compilado al lado, usa ese.
rem  2) Si no, usa Python: la primera vez crea un entorno (.venv)
rem     e instala las dependencias; despues arranca enseguida.
rem ============================================================

if exist "ShadowLamp.exe" (
    "ShadowLamp.exe" app
    goto :fin
)
if exist "dist\ShadowLamp\ShadowLamp.exe" (
    "dist\ShadowLamp\ShadowLamp.exe" app
    goto :fin
)

set "PY="
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
    where python >nul 2>nul
    if not errorlevel 1 set "PY=python"
)
if not defined PY goto :sinpython

if not exist ".venv\Scripts\python.exe" (
    echo Creando el entorno de Python - solo la primera vez...
    %PY% -m venv .venv
    if errorlevel 1 goto :errorentorno
)

if not exist ".venv\listo.txt" (
    echo Instalando dependencias - solo la primera vez, puede tardar unos minutos...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    findstr /v /i /b "embreex" requirements.txt > ".venv\req-core.txt"
    ".venv\Scripts\python.exe" -m pip install -r ".venv\req-core.txt"
    if errorlevel 1 goto :errorpip
    rem embreex acelera la simulacion; si no se puede instalar, el programa funciona igual pero mas lento
    ".venv\Scripts\python.exe" -m pip install embreex
    if errorlevel 1 echo Aviso: embreex no se pudo instalar. La simulacion de la sombra sera mas lenta.
    echo listo> ".venv\listo.txt"
)

".venv\Scripts\python.exe" -m shadowlamp app
goto :fin

:sinpython
echo.
echo No se encontro Python en esta computadora.
echo Instalalo desde https://www.python.org/downloads/ - version 3.11 o 3.12 -
echo marcando la opcion "Add python.exe to PATH", y despues volve a abrir este archivo.
echo.
pause
exit /b 1

:errorentorno
echo.
echo No pude crear el entorno de Python. Borra la carpeta .venv si existe y proba de nuevo.
echo.
pause
exit /b 1

:errorpip
echo.
echo Fallo la instalacion de dependencias. Revisa la conexion a internet.
echo Si el error menciona una version de Python, instala Python 3.12 desde python.org,
echo borra la carpeta .venv y abri este archivo de nuevo.
echo.
pause
exit /b 1

:fin
if errorlevel 1 (
    echo.
    echo ShadowLamp termino con un error. Copia el mensaje de arriba si necesitas ayuda.
    pause
)
endlocal
