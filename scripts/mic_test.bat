@echo off
rem Sparky microphone test: loads the mic test program onto Sparky (USB) and shows the live result.
rem Afterwards run sparky_firmware.bat to put Sparky's normal firmware back.
title Sparky microphone test
cd /d "%~dp0.."
set CLI=C:\Program Files\Arduino CLI\arduino-cli.exe

rem close anything still holding the serial port (an old test window)
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -match 'mic_live|miniterm|serial_watch' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1

set PORT=
for /f "tokens=1" %%p in ('"%CLI%" board list ^| findstr /b COM') do if not defined PORT set PORT=%%p
if not defined PORT (
  echo Sparky is not connected. Plug the USB cable into the ESP32's own USB port and try again.
  pause
  exit /b 1
)
echo Sparky found on %PORT%. Building and loading the microphone test program (about 30 seconds)...
rem always build first: uploading alone sends whatever was built last, which may be an old version
"%CLI%" compile --fqbn esp32:esp32:esp32:PartitionScheme=no_ota firmware\tools\mic_test
if errorlevel 1 (
  echo The test program did not build. Nothing was changed on Sparky.
  pause
  exit /b 1
)
"%CLI%" upload --fqbn esp32:esp32:esp32:PartitionScheme=no_ota -p %PORT% firmware\tools\mic_test
if errorlevel 1 (
  echo Could not load the test program. Is another program using %PORT%?
  pause
  exit /b 1
)
echo.
echo  HEARING (level bar)  = the microphone works. Talk to see the bar move.
echo  NOT HEARING          = no sound reaching the ESP32: check the mic's solder joints and wires.
echo  Close this window when you are done, then run "Sparky normal firmware".
echo.
.venv\Scripts\python.exe scripts\mic_live.py %PORT%
pause
