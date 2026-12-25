@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem Run FiveM-Forge from this folder without installing it.
rem No parenthesised block around the python call: %ERRORLEVEL% inside one is expanded before python runs.
set "FIVEM_FORGE_ROOT=%~dp0"
rem The caller's folder must not shadow the package.
set "PYTHONSAFEPATH=1"
if not exist "%FIVEM_FORGE_ROOT%.venv\Scripts\python.exe" goto system_python
"%FIVEM_FORGE_ROOT%.venv\Scripts\python.exe" -m fivemforge %*
exit /b %ERRORLEVEL%
:system_python
set "PYTHONPATH=%FIVEM_FORGE_ROOT%src;%PYTHONPATH%"
python -m fivemforge %*
exit /b %ERRORLEVEL%
