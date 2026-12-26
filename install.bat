@echo off
chcp 65001 >nul
title KAFLX MOSH - installer
echo.
echo  KAFLX MOSH installer
echo  --------------------
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0installer\install.ps1"
echo.
pause
