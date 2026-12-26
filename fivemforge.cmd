@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem Run FiveM-Forge from this folder without installing it.
rem No parenthesised block around the python call: %ERRORLEVEL% inside one is expanded before python runs.
set "FIVEM_FORGE_ROOT=%~dp0"
rem The caller's folder must shadow neither the package nor python.exe.
set "PYTHONSAFEPATH=1"
set "NoDefaultCurrentDirectoryInExePath=1"
set "PYTHONPATH=%FIVEM_FORGE_ROOT%src"
if not exist "%FIVEM_FORGE_ROOT%.venv\Scripts\python.exe" goto system_python
"%FIVEM_FORGE_ROOT%.venv\Scripts\python.exe" "%FIVEM_FORGE_ROOT%src\start.py" %*
exit /b %ERRORLEVEL%
:system_python
python "%FIVEM_FORGE_ROOT%src\start.py" %*
exit /b %ERRORLEVEL%
