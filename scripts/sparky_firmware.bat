@echo off
rem Puts Sparky's normal firmware back (after the microphone test). Voice lines are kept (same partition layout).
title Sparky normal firmware
cd /d "%~dp0.."
set CLI=C:\Program Files\Arduino CLI\arduino-cli.exe

powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -match 'mic_live|miniterm|serial_watch' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1

set PORT=
for /f "tokens=1" %%p in ('"%CLI%" board list ^| findstr /b COM') do if not defined PORT set PORT=%%p
if not defined PORT (
  echo Sparky is not connected. Plug the USB cable into the ESP32's own USB port and try again.
  pause
  exit /b 1
)
echo Sparky found on %PORT%. Building and loading Sparky's normal firmware (1-2 minutes)...
"%CLI%" compile --fqbn esp32:esp32:esp32:PartitionScheme=no_ota firmware\sparky
if errorlevel 1 (
  echo The firmware did not build. Nothing was changed on Sparky.
  pause
  exit /b 1
)
"%CLI%" upload --fqbn esp32:esp32:esp32:PartitionScheme=no_ota -p %PORT% firmware\sparky
if errorlevel 1 (
  echo Could not load the firmware. Is another program using %PORT%?
  pause
  exit /b 1
)
echo.
echo Done. Sparky restarts with its normal firmware and connects to the hotspot in about 10 seconds.
pause
