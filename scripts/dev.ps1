<#
.SYNOPSIS
  Builds what is missing and runs the local version: rules engine, API and web app.

.DESCRIPTION
  Everything runs on this computer without Docker, cloud accounts or API keys. Data is kept in var/.
  The first start downloads two small open models (about 150 MB) and loads the tariff data. Stop with Ctrl+C.

.EXAMPLE
  .\scripts\dev.ps1                          # http://127.0.0.1:8000, answers built from checked facts, no language model
  .\scripts\dev.ps1 -Model qwen3:8b          # answers written by a model in Ollama on this computer
  .\scripts\dev.ps1 -Reload                  # also Vite with hot reload on http://localhost:5173
#>
param(
    [string]$Model = '',
    [switch]$Reload,
    [switch]$Rebuild
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$env:Path = "$Root\.tools\node;$env:Path"
$env:PYTHONUTF8 = '1'

function Test-Stale {
    # True if the target is missing or older than any source file.
    param([string]$Target, [string[]]$Sources)
    if ($Rebuild -or -not (Test-Path $Target)) { return $true }
    $newest = Get-ChildItem $Sources -Recurse -File | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    return $newest.LastWriteTime -gt (Get-Item $Target).LastWriteTime
}

function Invoke-Step {
    param([string]$Name, [string]$Folder, [scriptblock]$Step)
    Write-Host "[build] $Name"
    Push-Location $Folder
    try {
        # Windows PowerShell treats progress messages on stderr as errors when the output is redirected.
        $ErrorActionPreference = 'Continue'
        & $Step
        if ($LASTEXITCODE -ne 0) { throw "$Name failed" }
    } finally { Pop-Location }
}

if (-not (Test-Path '.venv') -or -not (Test-Path '.tools\node')) { & "$PSScriptRoot\bootstrap.ps1" }
if (-not (Get-Command java -ErrorAction SilentlyContinue)) {
    throw 'Java 17 or newer is missing. Install it with: winget install EclipseAdoptium.Temurin.17.JDK'
}

$engine = 'services\rules-engine'
if (Test-Stale "$engine\target\rules-engine.jar" "$engine\src\main", "$engine\pom.xml") {
    Invoke-Step 'Rules engine (Java)' $engine { & .\mvnw.cmd -q -B -ntp -DskipTests package }
}
if (-not (Test-Path 'web\node_modules')) { Invoke-Step 'Web packages' 'web' { & npm.cmd ci --no-audit --no-fund } }
if (Test-Stale 'web\dist\index.html' 'web\src', 'web\index.html', 'web\package-lock.json') {
    Invoke-Step 'Web app (TypeScript)' 'web' { & npm.cmd run build --silent }
}

$env:NIRYAT_WEB_DIST = 'web/dist'
if ($Model) { $env:NIRYAT_LLM_PROVIDER = 'ollama'; $env:NIRYAT_LLM_MODEL = $Model }

$started = @()
try {
    if (Get-NetTCPConnection -LocalPort 8081 -State Listen -ErrorAction SilentlyContinue) {
        Write-Host '[skip] Something already listens on port 8081. If it is an old rules engine, stop it to use the new one.'
    } else {
        New-Item -ItemType Directory -Force 'var\run' | Out-Null
        # Windows locks a running jar. A copy keeps the next Maven build working while this one runs.
        Copy-Item "$engine\target\rules-engine.jar" 'var\run\rules-engine.jar' -Force
        $started += Start-Process java -ArgumentList '-XX:TieredStopAtLevel=1', '-jar', 'var\run\rules-engine.jar', '--server.address=127.0.0.1' `
            -NoNewWindow -PassThru -RedirectStandardOutput 'var\run\engine.log' -RedirectStandardError 'var\run\engine.err.log'
    }
    if ($Reload) {
        $started += Start-Process node -ArgumentList 'node_modules/vite/bin/vite.js' -WorkingDirectory 'web' -NoNewWindow -PassThru
    }
    Write-Host '[start] Open http://127.0.0.1:8000 when the line "ready" appears. Stop with Ctrl+C.'
    $ErrorActionPreference = 'Continue'
    & .\.venv\Scripts\niryat.exe serve
} finally {
    $started | Where-Object { -not $_.HasExited } | Stop-Process -Force
}
