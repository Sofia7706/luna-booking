@echo off
set "PYTHONUTF8=1"
cd /d "%~dp0"
set "PY=python"
if exist "runtime\python.exe" set "PY=runtime\python.exe"
"%PY%" launch.py 
if errorlevel 1 pause
