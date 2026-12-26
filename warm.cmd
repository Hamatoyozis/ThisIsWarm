@echo off
setlocal
set "PYTHONPATH=%~dp0"
set "PYTHON=py -3"
if exist "%~dp0python\python.exe" set PYTHON="%~dp0python\python.exe"
%PYTHON% -m thisiswarm %*
