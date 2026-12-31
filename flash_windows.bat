@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Please run install_windows.bat first!
    pause
    exit /b 1
)

if "%~1"=="" (
    echo Flashing bundled default firmware: firmware_bin\openscope-2c53t-ownfpga-meter-pclink.bin
    echo (Tip: drag-and-drop another .bin or pass "coldtrace" to flash a different build.)
    .venv\Scripts\python.exe tools\flash_firmware.py
) else (
    .venv\Scripts\python.exe tools\flash_firmware.py "%~1" %2 %3 %4
)
pause
