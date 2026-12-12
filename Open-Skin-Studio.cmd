@echo off
setlocal
title Evrima Skin Studio
if not exist "%~dp0runtime\pythonw.exe" goto missing
if not exist "%~dp0app\launch.py" goto missing
if not exist "%~dp0app\studio\editor\skin_editor.py" goto missing
if /i "%~1"=="--check-startup" goto check
start "" "%~dp0runtime\pythonw.exe" -I -B -X utf8 "%~dp0app\launch.py"
exit /b %errorlevel%
:check
"%~dp0runtime\python.exe" -I -B -X utf8 "%~dp0app\launch.py" --check-startup "%~f2"
exit /b %errorlevel%
:missing
echo Please extract the entire Skin Studio ZIP into a folder before opening it.
pause
exit /b 1
