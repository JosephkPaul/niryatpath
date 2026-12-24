<#
.SYNOPSIS
  Starts or stops the open-source stack in Docker.

.EXAMPLE
  .\scripts\stack.ps1                         # app on http://localhost:8080
  .\scripts\stack.ps1 -With office,observe    # + back office, console, Grafana, Prometheus, MLflow
  .\scripts\stack.ps1 -Model qwen2.5:7b-instruct
  .\scripts\stack.ps1 -Down                   # stops everything, keeps the data
#>
param(
    [ValidateSet('office', 'observe')][string[]]$With = @(),
    [string]$Model = '',
    [switch]$NoBuild,
    [switch]$Down
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Compose = Join-Path $Root 'infra\compose'
$EnvFile = Join-Path $Compose '.env'

function New-Secret {
    $bytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return ([BitConverter]::ToString($bytes) -replace '-', '').ToLower()
}

if (-not (Test-Path $EnvFile)) {
    $lines = 'POSTGRES_PASSWORD', 'JWT_SECRET', 'DJANGO_SECRET_KEY', 'GRAFANA_PASSWORD' | ForEach-Object { "$_=$(New-Secret)" }
    [IO.File]::WriteAllLines($EnvFile, $lines)
    Write-Host "[new ] Random passwords are in $EnvFile"
}

$env:RELEASE = (git -C $Root rev-parse --short HEAD)
if ($Model) {
    $env:LLM_PROVIDER = 'ollama'; $env:LLM_MODEL = $Model
    # Only a language model can lead the CrewAI crew, and its packages double the size of the image.
    $env:API_EXTRAS = '--extra postgres --extra ollama --extra mlflow --extra crew'
}
# The official texts are stored once for all stages (docs/adr/0014-shared-library.md). The containers only read them.
if (-not $env:SHARED_DIR -and -not (Select-String -Path $EnvFile -Pattern '^SHARED_DIR=.' -Quiet)) {
    for ($folder = $Root; $folder; $folder = Split-Path -Parent $folder) {
        $shared = Join-Path $folder 'shared'
        if (Test-Path (Join-Path $shared 'documents')) { $env:SHARED_DIR = $shared -replace '\\', '/'; break }
    }
    if (-not $env:SHARED_DIR) { Write-Host '[note] There is no folder "shared", so the assistant answers from our notes only.' }
}
if ($With -contains 'observe') { $env:MLFLOW_TRACKING_URI = 'http://mlflow:5000' }

$arguments = @('compose', '--project-directory', $Compose)
foreach ($name in $(if ($Down) { 'office', 'observe', 'lakehouse' } else { $With })) { $arguments += '--profile', $name }
if ($Down) { $arguments += 'down' } else {
    $arguments += 'up', '--detach'
    if (-not $NoBuild) { $arguments += '--build' }
}
$ErrorActionPreference = 'Continue'   # docker writes its progress to stderr
& docker @arguments
if ($LASTEXITCODE -ne 0) { throw 'docker compose failed' }
if ($Down) { return }

$Address = 'http://localhost:8080'
$until = (Get-Date).AddMinutes(2)
while ($true) {
    try { Invoke-WebRequest "$Address/readyz" -UseBasicParsing -TimeoutSec 3 | Out-Null; break } catch {
        if ((Get-Date) -gt $until) { throw "No answer from $Address. Look at: docker compose --project-directory `"$Compose`" logs" }
        Start-Sleep -Seconds 1
    }
}
Write-Host "[ ok ] NiryatPath   $Address"
if ($With -contains 'office') {
    Write-Host '[ ok ] Back office  http://localhost:8090'
    Write-Host '[ ok ] Console      http://localhost:8501'
}
if ($With -contains 'observe') {
    Write-Host '[ ok ] Grafana      http://localhost:3000'
    Write-Host '[ ok ] MLflow       http://localhost:5000'
}
