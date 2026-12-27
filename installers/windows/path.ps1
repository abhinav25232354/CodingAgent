param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("Add", "Remove")]
    [string]$Action,

    [Parameter(Mandatory = $true)]
    [string]$Directory
)

$trimCharacters = [char[]]@("\", "/")
$normalized = [System.IO.Path]::GetFullPath($Directory).TrimEnd($trimCharacters)
$current = [Environment]::GetEnvironmentVariable("Path", "User")
$entries = @()
if (-not [string]::IsNullOrWhiteSpace($current)) {
    $entries = @($current -split ";" | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
}

if ($Action -eq "Add") {
    $alreadyPresent = $false
    foreach ($entry in $entries) {
        if ($entry.Trim().TrimEnd($trimCharacters) -ieq $normalized) {
            $alreadyPresent = $true
            break
        }
    }
    if (-not $alreadyPresent) {
        $entries += $normalized
    }
}
else {
    $entries = @(
        $entries | Where-Object {
            $_.Trim().TrimEnd($trimCharacters) -ine $normalized
        }
    )
}

[Environment]::SetEnvironmentVariable("Path", ($entries -join ";"), "User")
