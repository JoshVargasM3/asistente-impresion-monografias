@echo off
REM ============================================================
REM  Genera el instalador de Windows del Asistente de Impresión
REM  Requisitos: Python 3 instalado y (opcional) Inno Setup 6.
REM  Resultado:  packaging\salida\AsistenteImpresion-Setup.exe
REM ============================================================
setlocal
cd /d %~dp0\..

echo [1/3] Instalando PyInstaller...
python -m pip install --quiet pyinstaller
if errorlevel 1 goto :error

echo [2/3] Generando AsistenteImpresion.exe (un solo archivo, sin consola)...
python -m PyInstaller --onefile --noconsole --name AsistenteImpresion ^
  --distpath packaging\dist --workpath packaging\build --specpath packaging ^
  asistente-impresion.py
if errorlevel 1 goto :error

echo [3/3] Compilando el instalador con Inno Setup...
where ISCC >nul 2>nul
if errorlevel 1 (
  echo.
  echo Inno Setup no esta instalado: el ejecutable quedo en packaging\dist\AsistenteImpresion.exe
  echo Para generar el instalador, instala Inno Setup 6 desde https://jrsoftware.org/isdl.php
  echo y vuelve a correr este archivo, o usa GitHub Actions ^(ver packaging\LEEME.md^).
  goto :fin
)
ISCC packaging\instalador.iss
if errorlevel 1 goto :error
echo.
echo LISTO: packaging\salida\AsistenteImpresion-Setup.exe

:fin
pause
exit /b 0

:error
echo.
echo ERROR durante la generacion. Revisa los mensajes de arriba.
pause
exit /b 1
