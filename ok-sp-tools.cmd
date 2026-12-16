@echo off
setlocal
cd /d "%~dp0"
if exist "..\python\pythonw.exe" (
    start "" "..\python\pythonw.exe" -B -X utf8 main.py --tools
    exit /b
)
if not exist "runtime\pythonw.exe" (
    echo Missing runtime. Extract the entire portable ZIP first.
    pause
    exit /b 1
)
start "" "runtime\pythonw.exe" -B -X utf8 main.py --tools
