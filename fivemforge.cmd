@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem Run FiveM-Forge from this folder without installing it.
rem No parenthesised block around the python call: %ERRORLEVEL% inside one is expanded before python runs.
set "FIVEM_FORGE_ROOT=%~dp0"
rem The caller's folder must shadow neither the package nor python.exe.
set "PYTHONSAFEPATH=1"
set "NoDefaultCurrentDirectoryInExePath=1"
set "PYTHONPATH=%FIVEM_FORGE_ROOT%src"
rem The Python the installer brought comes first, then the environment it made, then the one of this PC. -S: nothing that is installed there is loaded.
set "FIVEM_FORGE_PYTHON=%FIVEM_FORGE_ROOT%.forge\tools\python\python.exe"
if not exist "%FIVEM_FORGE_PYTHON%" set "FIVEM_FORGE_PYTHON=%FIVEM_FORGE_ROOT%.venv\Scripts\python.exe"
if not exist "%FIVEM_FORGE_PYTHON%" set "FIVEM_FORGE_PYTHON=python"
"%FIVEM_FORGE_PYTHON%" -S "%FIVEM_FORGE_ROOT%src\start.py" %*
exit /b %ERRORLEVEL%
