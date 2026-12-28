@echo off
setlocal
cd /d "%~dp0app"
python -B -X utf8 server.py --open %*
if errorlevel 1 pause
