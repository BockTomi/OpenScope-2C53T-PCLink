@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Running install_windows.bat first...
    call install_windows.bat
)

set "PORT=8765"
if not "%OPENSCOPE_PORT%"=="" set "PORT=%OPENSCOPE_PORT%"
set "URL=http://127.0.0.1:%PORT%"

powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 '%URL%/api/meta' | Out-Null; exit 0 } catch { exit 1 }"
if errorlevel 1 (
    start "OpenScope-2C53T Server" /min .venv\Scripts\python.exe -m openscope_pclink.server --port %PORT% %*
    for /L %%i in (1,1,25) do (
        powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 '%URL%/api/meta' | Out-Null; exit 0 } catch { exit 1 }" && goto :open_ui
        timeout /t 1 /nobreak >nul
    )
)

:open_ui
if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" (
    start "" "%ProgramFiles%\Google\Chrome\Application\chrome.exe" --app=%URL%
) else if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" (
    start "" "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" --app=%URL%
) else if exist "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" (
    start "" "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" --app=%URL%
) else (
    start "" "%URL%"
)
