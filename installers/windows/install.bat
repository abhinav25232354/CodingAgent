@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..\..") do set "PROJECT_ROOT=%%~fI"
set "APP_HOME=%LOCALAPPDATA%\Programs\DexCode"
set "BIN_DIR=%APP_HOME%\bin"
set "CONFIG_HOME=%APPDATA%\DexCode"
set "STANDALONE=%PROJECT_ROOT%\dist\dexcode.exe"

echo.
echo Installing DexCode for the current Windows user...
echo Install directory: "%APP_HOME%"

if not defined LOCALAPPDATA (
    echo ERROR: LOCALAPPDATA is not set. Run this installer from a normal user account.
    exit /b 1
)
if not defined APPDATA (
    echo ERROR: APPDATA is not set. Run this installer from a normal user account.
    exit /b 1
)

if not exist "%APP_HOME%" mkdir "%APP_HOME%"
if not exist "%BIN_DIR%" mkdir "%BIN_DIR%"
if not exist "%CONFIG_HOME%" mkdir "%CONFIG_HOME%"
if errorlevel 1 goto :error

if exist "%PROJECT_ROOT%\settings\settings.json" if not exist "%CONFIG_HOME%\settings.json" (
    copy /Y "%PROJECT_ROOT%\settings\settings.json" "%CONFIG_HOME%\settings.json" >nul
    if errorlevel 1 goto :error
)
if exist "%PROJECT_ROOT%\settings\system_prompts.json" if not exist "%CONFIG_HOME%\system_prompts.json" (
    copy /Y "%PROJECT_ROOT%\settings\system_prompts.json" "%CONFIG_HOME%\system_prompts.json" >nul
    if errorlevel 1 goto :error
)

if exist "%STANDALONE%" goto :install_standalone
goto :install_python

:install_standalone
echo Found standalone build. Installing without requiring Python...
copy /Y "%STANDALONE%" "%APP_HOME%\dexcode.exe" >nul
if errorlevel 1 goto :error
if exist "%APP_HOME%\venv" rmdir /S /Q "%APP_HOME%\venv"
goto :create_launcher

:install_python
echo No standalone build found; checking for Python 3.10 or newer...
set "PYTHON_EXE="
for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do set "PYTHON_EXE=%%P"
if not defined PYTHON_EXE for /f "delims=" %%P in ('python -c "import sys; print(sys.executable)" 2^>nul') do set "PYTHON_EXE=%%P"
if not defined PYTHON_EXE (
    echo ERROR: Python 3.10 or newer was not found, and "%STANDALONE%" is not available.
    echo Build or obtain dist\dexcode.exe for a Python-free install, or install Python 3.10+ and retry.
    exit /b 1
)
"%PYTHON_EXE%" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
    echo ERROR: "%PYTHON_EXE%" is older than Python 3.10. Install Python 3.10+ and retry.
    exit /b 1
)
if exist "%APP_HOME%\dexcode.exe" del /Q "%APP_HOME%\dexcode.exe"
"%PYTHON_EXE%" -m venv "%APP_HOME%\venv"
if errorlevel 1 goto :error
pushd "%PROJECT_ROOT%"
call "%APP_HOME%\venv\Scripts\python.exe" -m pip install --upgrade pip
set "INSTALL_ERROR=%ERRORLEVEL%"
if "%INSTALL_ERROR%"=="0" call "%APP_HOME%\venv\Scripts\python.exe" -m pip install --force-reinstall ".[docs]"
if "%INSTALL_ERROR%"=="0" set "INSTALL_ERROR=%ERRORLEVEL%"
popd
if not "%INSTALL_ERROR%"=="0" goto :error

:create_launcher
(
    echo @echo off
    echo setlocal
    echo if exist "%%APPDATA%%\DexCode\settings.json" set "DEXCODE_CONFIG_DIR=%%APPDATA%%\DexCode"
    echo if exist "%%~dp0..\dexcode.exe" ^(
    echo     "%%~dp0..\dexcode.exe" %%*
    echo     exit /b %%ERRORLEVEL%%
    echo ^)
    echo "%%~dp0..\venv\Scripts\dexcode.exe" %%*
    echo exit /b %%ERRORLEVEL%%
) > "%BIN_DIR%\dexcode.cmd"
if errorlevel 1 goto :error

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT_DIR%path.ps1" -Action Add -Directory "%BIN_DIR%"
if errorlevel 1 (
    echo WARNING: Could not update your user PATH. Add "%BIN_DIR%" to PATH manually.
) else (
    echo Added DexCode to your user PATH.
)

echo.
echo Checking Ollama and the configured model...
call "%BIN_DIR%\dexcode.cmd" --version
call "%BIN_DIR%\dexcode.cmd" --check
if errorlevel 1 (
    echo DexCode is installed, but Ollama or its configured model needs attention.
    echo No model was downloaded. Follow the instructions above, then run "dexcode --check".
)
echo.
echo Installation complete. Open a new terminal in a project directory and run:
echo   cd C:\path\to\your\project
echo   dexcode
echo.
pause
exit /b 0

:error
echo.
echo ERROR: DexCode installation did not complete. Review the message above and retry.
pause
exit /b 1
