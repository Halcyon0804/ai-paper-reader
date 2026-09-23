@echo off
chcp 65001 >nul
cd /d "%~dp0"
title AI Paper Reader - restart dev environment
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\dev_restart.ps1" %*
echo.
pause
