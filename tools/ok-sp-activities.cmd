@echo off
setlocal
cd /d "%~dp0"
set "OK_DISABLE_PYAPPIFY=1"
if not exist "data\apps\ok-sp\python\pythonw.exe" exit /b 1
call "%~dp0ok-sp.cmd" --activities
