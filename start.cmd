@echo off
rem Starts LitFlow and opens it in the browser. Keep this window open while you use the app.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo LitFlow is not installed yet. Follow the Quickstart in README.md.
  pause
  exit /b 1
)
rem Wait for the server to answer first, so the browser never shows "site can't be reached".
start "" /b powershell -NoProfile -Command "for ($i = 0; $i -lt 60; $i++) { try { Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8080/api/health | Out-Null; Start-Process http://127.0.0.1:8080; break } catch { Start-Sleep 1 } }"
".venv\Scripts\python.exe" -m uvicorn backend.main:app --host 127.0.0.1 --port 8080 --workers 1
pause
