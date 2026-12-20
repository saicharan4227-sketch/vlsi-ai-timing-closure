@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>&1
if not errorlevel 1 (
  py -3 --version >nul 2>&1
  if not errorlevel 1 (
    py -3 scripts\upload_server.py --open
    goto :end
  )
)

where python >nul 2>&1
if not errorlevel 1 (
  python --version >nul 2>&1
  if not errorlevel 1 (
    python scripts\upload_server.py --open
    goto :end
  )
)

echo Python 3 is required to launch the dashboard. No software was installed.
echo Install Python 3, then launch this shortcut again.
pause

:end
endlocal
