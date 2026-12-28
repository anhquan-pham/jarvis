@echo off
rem Starts JARVIS. Double-click this file, or a shortcut to it.
title J.A.R.V.I.S
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Creating .venv...
    py -m venv .venv || python -m venv .venv || goto failed
)
echo Checking packages. The first run takes a few minutes.
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt || goto failed
".venv\Scripts\python.exe" run.py || goto failed
exit /b 0

:failed
echo.
echo JARVIS stopped with an error. Read the message above.
pause
exit /b 1
