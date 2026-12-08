@echo off
title Asistente de Impresion - Monografias en linea
cd /d %~dp0
echo ============================================================
echo   Asistente de Impresion - Monografias en linea
echo   Deja esta ventana abierta mientras usas la tienda.
echo ============================================================
python asistente-impresion.py
if errorlevel 1 (
  echo.
  echo No se encontro Python. Instalalo desde https://www.python.org
  pause
)
