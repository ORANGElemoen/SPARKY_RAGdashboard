@echo off
rem Sparky hears through the LAPTOP's microphone (for a board whose own microphone has failed).
rem Hold Sparky's button and speak towards the laptop as usual. Takes effect within 2 seconds.
cd /d "%~dp0.."
if not exist data mkdir data
type nul > data\laptop_mic.on
echo.
echo  Laptop microphone ON.
echo  Hold Sparky's button, speak towards the LAPTOP, let go. Sparky answers out loud.
echo  (The Sparky server must be running. Run "Sparky laptop mic OFF" to go back to Sparky's own microphone.)
echo.
timeout /t 6 >nul
