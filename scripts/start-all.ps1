$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$BotScript = Join-Path $RepoRoot "scripts\start-bot.ps1"
$NapCatScript = Join-Path $RepoRoot "scripts\start-napcat.ps1"

Start-Process powershell.exe -WindowStyle Minimized -ArgumentList @(
    "-NoProfile",
    "-ExecutionPolicy", "Bypass",
    "-File", "`"$BotScript`""
)

Start-Sleep -Seconds 2

Start-Process powershell.exe -WindowStyle Normal -ArgumentList @(
    "-NoProfile",
    "-ExecutionPolicy", "Bypass",
    "-File", "`"$NapCatScript`""
)
