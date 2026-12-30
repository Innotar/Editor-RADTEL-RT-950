@echo off
rem Abre o Editor RT-950 com o Python oficial que esta nesta pasta.
if not exist "%~dp0python\pythonw.exe" (
  echo Extraia o .zip inteiro antes de abrir este arquivo.
  pause
  exit /b 1
)
start "" "%~dp0python\pythonw.exe" "%~dp0programa\main.py" %*
