@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
for %%I in ("%SCRIPT_DIR%..\..") do set "PROJECT_ROOT=%%~fI"
set "APP_HOME=%LOCALAPPDATA%\Programs\DexCode"
set "BIN_DIR=%APP_HOME%\bin"
set "CONFIG_HOME=%APPDATA%\DexCode"
set "STANDALONE=%PROJECT_ROOT%\dist\dexcode.exe"

call :banner INSTALLER
call :status "[1/5] Checking requirements" heading

if not defined LOCALAPPDATA (
    echo ERROR: LOCALAPPDATA is not set. Run this installer from a normal user account.
    goto :error
)
if not defined APPDATA (
    echo ERROR: APPDATA is not set. Run this installer from a normal user account.
    goto :error
)

if not exist "%STANDALONE%" goto :check_python
goto :requirements_ready

:check_python
set "PYTHON_EXE="
for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do set "PYTHON_EXE=%%P"
if not defined PYTHON_EXE for /f "delims=" %%P in ('python -c "import sys; print(sys.executable)" 2^>nul') do set "PYTHON_EXE=%%P"
if not defined PYTHON_EXE (
    echo ERROR: Python 3.10+ was not found, and "%STANDALONE%" is not available.
    echo Install Python 3.10+ or include a standalone dist\dexcode.exe build.
    goto :error
)
"%PYTHON_EXE%" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
    echo ERROR: "%PYTHON_EXE%" is older than Python 3.10. Install Python 3.10+ and retry.
    goto :error
)

:requirements_ready
call :status "[1/5] Requirements verified." success
call :status "[2/5] Preparing environment" heading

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

call :status "[2/5] Environment ready." success
call :status "[3/5] Installing dependencies" heading
if exist "%STANDALONE%" goto :install_standalone
goto :install_python

:install_standalone
call :status "Using standalone build; Python is not required." muted
copy /Y "%STANDALONE%" "%APP_HOME%\dexcode.exe" >nul
if errorlevel 1 goto :error
if exist "%APP_HOME%\venv" rmdir /S /Q "%APP_HOME%\venv"
call :status "[3/5] Standalone executable installed." success
goto :create_launcher

:install_python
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
if not exist "%APP_HOME%\venv\Scripts\dexcode.exe" goto :error
call :status "[3/5] Dependencies installed in DexCode's private environment." success

:create_launcher
call :status "[4/5] Configuring dexcode command" heading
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
    call :status "WARNING: Could not update your user PATH. Add %BIN_DIR% to PATH manually." warning
) else (
    call :status "[4/5] User PATH configured." success
)

call :status "[5/5] Verifying installation" heading
call "%BIN_DIR%\dexcode.cmd" --version
if errorlevel 1 goto :error
call :status "[5/5] DexCode launcher verified." success
call :status "Checking Ollama and the configured model..." heading
set "DEXCODE_NO_BANNER=1"
call "%BIN_DIR%\dexcode.cmd" --check
set "CHECK_ERROR=%ERRORLEVEL%"
set "DEXCODE_NO_BANNER="
if not "%CHECK_ERROR%"=="0" (
    call :status "DexCode is installed, but dexcode --check did not succeed." warning
    call :status "Review the diagnostic above, then run dexcode --check after addressing it." muted
    call :status "DexCode never downloads Ollama or models automatically." muted
)
call :status "Installation complete. Open a new terminal to pick up PATH changes." success
call :status "Then change to a project directory and run:" muted
call :status "  cd C:\path\to\your\project" accent
call :status "  dexcode" accent
echo.
pause
exit /b 0

:error
echo.
call :status "ERROR: DexCode installation did not complete. Review the message above and retry." error
pause
exit /b 1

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
