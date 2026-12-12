@echo off
setlocal
title Evrima Skin Studio - File Check
"%~dp0..\runtime\python.exe" -I -B -X utf8 "%~dp0..\app\verify.py"
set "result=%errorlevel%"
if /i not "%~1"=="--quiet" pause
exit /b %result%
