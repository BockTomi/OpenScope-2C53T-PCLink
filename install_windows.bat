@echo off
setlocal
cd /d "%~dp0"

echo =======================================================
echo   OpenScope-2C53T PC-Link Cockpit - Windows Installer
echo =======================================================
echo.

where py >nul 2>&1
if %errorlevel%==0 (
    set "PY_CMD=py -3"
) else (
    where python >nul 2>&1
    if %errorlevel%==0 (
        set "PY_CMD=python"
    ) else (
        echo [ERROR] Python 3.10+ not found!
        echo Download from https://www.python.org/downloads/ and check "Add Python to PATH".
        pause
        exit /b 1
    )
)

echo [1/3] Creating virtual environment (.venv)...
%PY_CMD% -m venv .venv
if errorlevel 1 (
    echo [ERROR] Failed to create .venv.
    pause
    exit /b 1
)

echo [2/3] Installing dependencies...
.venv\Scripts\python.exe -m pip install --upgrade pip --quiet
.venv\Scripts\pip.exe install -e .
if errorlevel 1 (
    echo [ERROR] Dependency installation failed.
    pause
    exit /b 1
)

echo [3/3] Creating Desktop shortcut...
powershell -NoProfile -Command "$s=(New-Object -COM WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop') + '\OpenScope-2C53T PC-Link.lnk'); $s.TargetPath='%~dp0start_windows.bat'; $s.WorkingDirectory='%~dp0'; $s.Save()"

echo.
echo [OK] Installation complete!
echo Double-click "OpenScope-2C53T PC-Link" on your Desktop or run start_windows.bat.
echo Tip: Run "start_windows.bat --lan" to view on a tablet/phone over WiFi.
pause
