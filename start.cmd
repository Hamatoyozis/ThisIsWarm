@echo off
cd /d "%~dp0"
py -3 -m thisiswarm --window start --open --admin >nul
