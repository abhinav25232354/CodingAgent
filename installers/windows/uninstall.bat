@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
set "APP_HOME=%LOCALAPPDATA%\Programs\DexCode"
set "BIN_DIR=%APP_HOME%\bin"
set "CONFIG_HOME=%APPDATA%\DexCode"

echo Uninstalling DexCode for the current Windows user...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%path.ps1" -Action Remove -Directory "%BIN_DIR%"
if errorlevel 1 echo WARNING: Remove "%BIN_DIR%" from your user PATH manually.

if exist "%APP_HOME%\venv" rmdir /S /Q "%APP_HOME%\venv"
if exist "%APP_HOME%\dexcode.exe" del /Q "%APP_HOME%\dexcode.exe"
if exist "%BIN_DIR%\dexcode.cmd" del /Q "%BIN_DIR%\dexcode.cmd"
if exist "%BIN_DIR%" rmdir "%BIN_DIR%" 2>nul
if exist "%APP_HOME%" rmdir "%APP_HOME%" 2>nul
if exist "%APP_HOME%" echo Keeping unrecognized files in "%APP_HOME%".

if exist "%CONFIG_HOME%" (
    echo.
    echo User settings are stored in "%CONFIG_HOME%".
    choice /C YN /N /M "Delete these settings and prompts? [Y/N] "
    if errorlevel 2 (
        echo Keeping user settings.
    ) else (
        rmdir /S /Q "%CONFIG_HOME%"
        if errorlevel 1 echo WARNING: Could not remove the user settings directory.
    )
)

echo DexCode files were removed. Conversation history was only held in memory.
echo Your project files and any kept settings were not touched.
pause
