@echo off
setlocal DisableDelayedExpansion
title Skin Studio - Editor Check
"%~dp0..\runtime\python.exe" -I -B -X utf8 "%~dp0..\app\check_editor.py" %*
set "result=%errorlevel%"
if /I "%~1"=="--quiet" exit /b %result%
if /I "%~2"=="--quiet" exit /b %result%
pause
exit /b %result%
