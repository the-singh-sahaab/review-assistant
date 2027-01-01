@echo off
rem Double-click to install, update and start LitFlow. Keep this window open while you use the app.
cd /d "%~dp0"
set "RUN=python"
where py >nul 2>nul && set "RUN=py -3"
%RUN% litflow.py %*
pause
