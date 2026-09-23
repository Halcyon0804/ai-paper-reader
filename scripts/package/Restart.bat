@echo off
chcp 65001 >nul
cd /d "%~dp0"
title AI Paper Reader - restart
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" -Restart
if errorlevel 1 pause
