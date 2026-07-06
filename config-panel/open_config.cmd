@echo off
rem ARMINO config panel launcher (double-click or run from cmd).
setlocal
set "PS=powershell"
where pwsh >nul 2>nul && set "PS=pwsh"
"%PS%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0open_config.ps1" %*
set "RC=%ERRORLEVEL%"
if "%~1"=="" ( echo. & pause )
exit /b %RC%
