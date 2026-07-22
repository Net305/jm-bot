$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RepoRoot

$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    throw "Virtualenv Python not found: $Python"
}

$LogDir = Join-Path $RepoRoot "logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogFile = Join-Path $LogDir "bot.log"
$ErrorLogFile = Join-Path $LogDir "bot.err.log"

$env:PYTHONUTF8 = "1"
$Process = Start-Process -FilePath $Python -ArgumentList @("-m", "jmrobot") -NoNewWindow -PassThru -RedirectStandardOutput $LogFile -RedirectStandardError $ErrorLogFile
$Process.WaitForExit()
exit $Process.ExitCode
