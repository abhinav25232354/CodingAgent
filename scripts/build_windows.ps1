$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$buildRoot = Join-Path $projectRoot ".venv-build"
$pythonCommand = Get-Command py -ErrorAction SilentlyContinue
if ($pythonCommand) {
    $pythonArgs = @("-3")
    & py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"
    if ($LASTEXITCODE -ne 0) {
        throw "Python 3.10 or newer is required to build DexCode."
    }
    $python = "py"
}
else {
    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if (-not $pythonCommand) {
        throw "Python 3.10 or newer is required to build DexCode."
    }
    $pythonArgs = @()
    $python = $pythonCommand.Source
    & $python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"
    if ($LASTEXITCODE -ne 0) {
        throw "Could not run Python."
    }
}

& $python @pythonArgs -m venv $buildRoot
if ($LASTEXITCODE -ne 0) {
    throw "Could not create the build virtual environment."
}

$venvPython = Join-Path $buildRoot "Scripts\python.exe"
& $venvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) {
    throw "Could not install pip in the build environment."
}

Push-Location $projectRoot
try {
    & $venvPython -m pip install ".[docs,installer]"
    if ($LASTEXITCODE -ne 0) {
        throw "Could not install DexCode build dependencies."
    }
}
finally {
    Pop-Location
}

$resources = Join-Path $projectRoot "src\offline_assistant\resources"
$specPath = Join-Path $projectRoot "build\pyinstaller"
$workPath = Join-Path $specPath "work"
$distPath = Join-Path $projectRoot "dist"
New-Item -ItemType Directory -Force -Path $specPath, $workPath, $distPath | Out-Null

& $venvPython -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --console `
    --name dexcode `
    --specpath $specPath `
    --workpath $workPath `
    --distpath $distPath `
    --add-data "$resources;offline_assistant/resources" `
    --collect-all prompt_toolkit `
    --collect-all wcwidth `
    --collect-all pypdf `
    --collect-all docx `
    (Join-Path $projectRoot "main.py")
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed to build dist\dexcode.exe."
}

$executable = Join-Path $distPath "dexcode.exe"
& $executable --version
if ($LASTEXITCODE -ne 0) {
    throw "The built dist\dexcode.exe failed its version check."
}

Write-Host "Built: $(Join-Path $distPath 'dexcode.exe')"
Write-Host "Include this executable with installers\windows\install.bat for a Python-free install."
