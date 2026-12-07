@echo off
rem Sparky hears through its OWN microphone again. Takes effect within 2 seconds.
cd /d "%~dp0.."
if exist data\laptop_mic.on del data\laptop_mic.on
echo.
echo  Laptop microphone OFF. Sparky uses its own microphone again.
echo.
timeout /t 4 >nul
