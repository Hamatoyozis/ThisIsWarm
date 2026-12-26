@echo off
rem Fetches the libraries (once, checked by their fingerprint) and builds both programs with the
rem compiler that is part of Windows.
cd /d "%~dp0"
where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")
%PY% tools\get_libraries.py || exit /b 1
call sensors\build.cmd || exit /b 1
call app\build.cmd || exit /b 1
echo Ready: ThisIsWarm.exe
