@echo off
setlocal
cd /d "%~dp0"
if not exist "runtime\pythonw.exe" (
    echo Missing runtime. Extract the entire portable ZIP first.
    pause
    exit /b 1
)
start "" "runtime\pythonw.exe" -B -X utf8 main.py --tools
