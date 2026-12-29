@echo off
setlocal EnableExtensions DisableDelayedExpansion
title FiveM-Forge
cd /d "%~dp0"
if not exist "%~dp0Install.ps1" goto not_unpacked
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install.ps1" -Ask
set "EXITCODE=%ERRORLEVEL%"
echo.
if not "%EXITCODE%"=="0" echo Something did not work, see above. You can start this file again, it continues where it stopped.
pause
exit /b %EXITCODE%
:not_unpacked
echo This file was started from inside the zip, so the rest of FiveM-Forge is missing.
echo.
echo 1. Close this window.
echo 2. Right-click the zip, choose "Extract All", and pick a folder where it may stay, for example Documents.
echo 3. Start START-HERE.bat in that folder.
echo.
pause
exit /b 2
