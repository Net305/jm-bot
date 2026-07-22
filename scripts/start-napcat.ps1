$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$NapCatRoot = Resolve-Path (Join-Path $RepoRoot "..\napcat-node")
$Node = Join-Path $NapCatRoot "node.exe"
$Entry = Join-Path $NapCatRoot "index.js"
$EnvFile = Join-Path $RepoRoot ".env"

function Get-DotEnvValue {
    param(
        [string]$Path,
        [string]$Name
    )

    if (-not (Test-Path $Path)) {
        return $null
    }

    $Pattern = "^\s*$([regex]::Escape($Name))\s*="
    $Line = Get-Content -Path $Path | Where-Object { $_ -match $Pattern } | Select-Object -Last 1
    if ($null -eq $Line) {
        return $null
    }

    $Value = ($Line -split "=", 2)[1].Trim()
    if ($Value.Length -ge 2 -and (($Value[0] -eq '"' -and $Value[-1] -eq '"') -or ($Value[0] -eq "'" -and $Value[-1] -eq "'"))) {
        $Value = $Value.Substring(1, $Value.Length - 2)
    }
    return $Value
}

$Account = $env:NAPCAT_QUICK_ACCOUNT
if ([string]::IsNullOrWhiteSpace($Account)) {
    $Account = $env:QQ_ACCOUNT
}
if ([string]::IsNullOrWhiteSpace($Account)) {
    $Account = Get-DotEnvValue -Path $EnvFile -Name "QQ_ACCOUNT"
}
if ([string]::IsNullOrWhiteSpace($Account)) {
    throw "QQ account is not configured. Set QQ_ACCOUNT in $EnvFile."
}

if (-not (Test-Path $Node)) {
    throw "NapCat node executable not found: $Node"
}
if (-not (Test-Path $Entry)) {
    throw "NapCat entry not found: $Entry"
}

$LogDir = Join-Path $RepoRoot "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogFile = Join-Path $LogDir "napcat.log"
$ErrorLogFile = Join-Path $LogDir "napcat.err.log"

Set-Location $NapCatRoot
$env:NAPCAT_QUICK_ACCOUNT = $Account
$Process = Start-Process -FilePath $Node -ArgumentList @($Entry, "-q", $Account) -NoNewWindow -PassThru -RedirectStandardOutput $LogFile -RedirectStandardError $ErrorLogFile
$Process.WaitForExit()
exit $Process.ExitCode
