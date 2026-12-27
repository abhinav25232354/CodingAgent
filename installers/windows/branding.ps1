param(
    [ValidateSet("INSTALLER", "UNINSTALLER")]
    [string]$Mode,
    [string]$Message,
    [ValidateSet("heading", "accent", "success", "warning", "error", "muted")]
    [string]$Kind = "heading"
)

# Keep this file ASCII-only for Windows PowerShell 5.1; decode the logo at runtime.
$script:ColorEnabled = -not (Test-Path Env:NO_COLOR) -and
    $env:TERM -ne "dumb" -and -not [Console]::IsOutputRedirected

function Write-DexCodeLine {
    param(
        [string]$Text,
        [string]$Role
    )

    if (-not $script:ColorEnabled) {
        Write-Output $Text
        return
    }

    $foreground = switch ($Role) {
        "heading" { "Blue" }
        "accent" { "Cyan" }
        "success" { "Green" }
        "warning" { "Yellow" }
        "error" { "Red" }
        "muted" { "Gray" }
        default { "Blue" }
    }
    Write-Host $Text -ForegroundColor $foreground
}

if ($Message) {
    Write-DexCodeLine -Text $Message -Role $Kind
    exit 0
}

$encodedArt = @(
    "4paI4paI4paI4paI4paI4paI4pWXIOKWiOKWiOKWiOKWiOKWiOKWiOKWiOKVl+KWiOKWiOKVlyAg4paI4paI4pWXIOKWiOKWiOKWiOKWiOKWiOKWiOKVlyDilojilojilojilojilojilojilZcg4paI4paI4paI4paI4paI4paI4pWXIOKWiOKWiOKWiOKWiOKWiOKWiOKWiOKVlw==",
    "4paI4paI4pWU4pWQ4pWQ4paI4paI4pWX4paI4paI4pWU4pWQ4pWQ4pWQ4pWQ4pWd4pWa4paI4paI4pWX4paI4paI4pWU4pWd4paI4paI4pWU4pWQ4pWQ4pWQ4pWQ4pWd4paI4paI4pWU4pWQ4pWQ4pWQ4paI4paI4pWX4paI4paI4pWU4pWQ4pWQ4paI4paI4pWX4paI4paI4pWU4pWQ4pWQ4pWQ4pWQ4pWd",
    "4paI4paI4pWRICDilojilojilZHilojilojilojilojilojilZcgICDilZrilojilojilojilZTilZ0g4paI4paI4pWRICAgICDilojilojilZEgICDilojilojilZHilojilojilZEgIOKWiOKWiOKVkeKWiOKWiOKWiOKWiOKWiOKVlw==",
    "4paI4paI4pWRICDilojilojilZHilojilojilZTilZDilZDilZ0gICDilojilojilZTilojilojilZcg4paI4paI4pWRICAgICDilojilojilZEgICDilojilojilZHilojilojilZEgIOKWiOKWiOKVkeKWiOKWiOKVlOKVkOKVkOKVnQ==",
    "4paI4paI4paI4paI4paI4paI4pWU4pWd4paI4paI4paI4paI4paI4paI4paI4pWX4paI4paI4pWU4pWdIOKWiOKWiOKVl+KVmuKWiOKWiOKWiOKWiOKWiOKWiOKVl+KVmuKWiOKWiOKWiOKWiOKWiOKWiOKVlOKVneKWiOKWiOKWiOKWiOKWiOKWiOKVlOKVneKWiOKWiOKWiOKWiOKWiOKWiOKWiOKVlw==",
    "4pWa4pWQ4pWQ4pWQ4pWQ4pWQ4pWdIOKVmuKVkOKVkOKVkOKVkOKVkOKVkOKVneKVmuKVkOKVnSAg4pWa4pWQ4pWdIOKVmuKVkOKVkOKVkOKVkOKVkOKVnSDilZrilZDilZDilZDilZDilZDilZ0g4pWa4pWQ4pWQ4pWQ4pWQ4pWQ4pWdIOKVmuKVkOKVkOKVkOKVkOKVkOKVkOKVnQ=="
)

$width = 0
try {
    $width = [Console]::WindowWidth
}
catch {
    $width = 0
}
if ($width -lt 1) {
    try {
        $width = $Host.UI.RawUI.WindowSize.Width
    }
    catch {
        $width = 0
    }
}
if ($width -lt 1 -and $env:COLUMNS -match "^\d+$") {
    $width = [int]$env:COLUMNS
}
if ($width -lt 1) {
    $width = 80
}
$unicodeOutput = -not [Console]::IsOutputRedirected -or
    $env:WT_SESSION -or [Console]::OutputEncoding.CodePage -eq 65001
$fullBanner = $width -ge 62 -and $unicodeOutput

if ($fullBanner) {
    for ($index = 0; $index -lt $encodedArt.Count; $index++) {
        $line = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($encodedArt[$index]))
        $role = if ($index -in @(1, 4)) { "accent" } else { "heading" }
        Write-DexCodeLine -Text $line -Role $role
    }
}
else {
    Write-DexCodeLine -Text "DEXCODE" -Role "heading"
}

if ($fullBanner) {
    Write-DexCodeLine -Text "              Developed by Abhinav" -Role "muted"
}
else {
    Write-DexCodeLine -Text "Developed by Abhinav" -Role "muted"
}
Write-DexCodeLine -Text "DEXCODE $Mode" -Role "accent"
Write-Output ""
