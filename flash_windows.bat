@echo off
setlocal
cd /d "%~dp0"

if "%~1"=="" (
    echo Usage: drag and drop a firmware .bin file onto flash_windows.bat
    echo   or run: flash_windows.bat path\to\openscope-2c53t-ownfpga-meter-pclink.bin
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Please run install_windows.bat first!
    pause
    exit /b 1
)

.venv\Scripts\python.exe tools\flash_firmware.py "%~1" %2 %3 %4
pause
