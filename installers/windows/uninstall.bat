@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
set "APP_HOME=%LOCALAPPDATA%\Programs\DexCode"
set "BIN_DIR=%APP_HOME%\bin"
set "CONFIG_HOME=%APPDATA%\DexCode"

call :banner UNINSTALLER
call :status "Uninstalling DexCode for the current Windows user..." heading
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%path.ps1" -Action Remove -Directory "%BIN_DIR%"
if errorlevel 1 call :status "WARNING: Remove the DexCode bin directory from your user PATH manually." warning

if exist "%APP_HOME%\venv" rmdir /S /Q "%APP_HOME%\venv"
if exist "%APP_HOME%\dexcode.exe" del /Q "%APP_HOME%\dexcode.exe"
if exist "%BIN_DIR%\dexcode.cmd" del /Q "%BIN_DIR%\dexcode.cmd"
if exist "%BIN_DIR%" rmdir "%BIN_DIR%" 2>nul
if exist "%APP_HOME%" rmdir "%APP_HOME%" 2>nul
if exist "%APP_HOME%" call :status "Keeping unrecognized files in %APP_HOME%." warning

if exist "%CONFIG_HOME%" (
    call :status "User settings are stored in %CONFIG_HOME%." warning
    choice /C YN /N /M "Delete these settings and prompts? [Y/N] "
    if errorlevel 2 (
        call :status "Keeping user settings." muted
    ) else (
        rmdir /S /Q "%CONFIG_HOME%"
        if errorlevel 1 call :status "WARNING: Could not remove the user settings directory." warning
    )
)

call :status "DexCode files were removed. Conversation history was only held in memory." success
call :status "Your project files and any kept settings were not touched." muted
pause
exit /b 0

:banner
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%branding.ps1" -Mode "%~1"
if errorlevel 1 (
    echo DEXCODE
    echo Developed by Abhinav
    echo DEXCODE %~1
)
echo.
exit /b 0

:status
set "DEXCODE_STATUS=%~1"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%branding.ps1" -Message "%DEXCODE_STATUS%" -Kind "%~2"
if errorlevel 1 echo %DEXCODE_STATUS%
exit /b 0
