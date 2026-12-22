<#
.SYNOPSIS
  Builds what is missing and runs the local version: rules engine, API and web app.

.DESCRIPTION
  Everything runs on this computer without Docker, cloud accounts or API keys. Data is kept in var/, models and trade
  documents in the shared folder. If Ollama and its models are there, the assistant writes in its own words, hears and
  reads documents. Without them it answers from rules and templates. Stop with Ctrl+C.

.EXAMPLE
  .\run.cmd                          # http://127.0.0.1:8000, with the models of Ollama if they are installed
  .\run.cmd -NoModel                 # answers from rules and templates only
  .\run.cmd -Model qwen3:8b          # another model from Ollama
  .\run.cmd -Reload                  # also Vite with hot reload on http://localhost:5173
#>
param(
    [string]$Model = 'gemma4:e4b-it-qat',
    [switch]$NoModel,
    [switch]$Reload,
    [switch]$Rebuild
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$env:Path = "$Root\.tools\node;$env:Path"
$env:PYTHONUTF8 = '1'
$SearchModel = 'bge-m3'
$Ollama = 'http://127.0.0.1:11434'

function Test-Stale {
    # True if the target is missing or older than any source file.
    param([string]$Target, [string[]]$Sources)
    if ($Rebuild -or -not (Test-Path $Target)) { return $true }
    $newest = Get-ChildItem $Sources -Recurse -File | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    return $newest.LastWriteTime -gt (Get-Item $Target).LastWriteTime
}

function Test-Listening {
    param([int]$Port)
    return [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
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

function Get-OllamaModels {
    # The names of the installed models, or nothing if Ollama does not answer.
    try { return @((Invoke-RestMethod "$Ollama/api/tags" -TimeoutSec 3).models.name) } catch { return @() }
}

if (Test-Listening 8000) { throw 'Something already listens on port 8000. Stop it first, it may be an older start of this app.' }
if (-not (Test-Path '.venv') -or -not (Test-Path '.tools\node')) { & "$PSScriptRoot\bootstrap.ps1" }
if (-not (Get-Command java -ErrorAction SilentlyContinue)) {
    throw 'Java 17 or newer is missing. Install it with: winget install EclipseAdoptium.Temurin.17.JDK'
}

$engine = 'services\rules-engine'
$jar = "$engine\target\rules-engine.jar"
if (Test-Stale $jar "$engine\src\main", "$engine\pom.xml") {
    Invoke-Step 'Rules engine (Java)' $engine { & .\mvnw.cmd -q -B -ntp -DskipTests package }
    # Maven gives the file a fixed date, so that equal builds are equal. Test-Stale needs the real one.
    (Get-Item $jar).LastWriteTime = Get-Date
}
if (-not (Test-Path 'web\node_modules')) { Invoke-Step 'Web packages' 'web' { & npm.cmd ci --no-audit --no-fund } }
if (Test-Stale 'web\dist\index.html' 'web\src', 'web\index.html', 'web\package-lock.json') {
    Invoke-Step 'Web app (TypeScript)' 'web' { & npm.cmd run build --silent }
}

$env:NIRYAT_WEB_DIST = 'web/dist'
New-Item -ItemType Directory -Force 'var\run' | Out-Null
$started = @()
try {
    if ($NoModel) {
        Write-Host '[model] None. Answers come from rules and templates.'
    } elseif (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
        Write-Host '[model] Ollama is not installed, so answers come from rules and templates. See README.md to add a model.'
    } else {
        if (-not (Test-Listening 11434)) {
            $started += Start-Process ollama -ArgumentList 'serve' -NoNewWindow -PassThru `
                -RedirectStandardOutput 'var\run\ollama.log' -RedirectStandardError 'var\run\ollama.err.log'
            foreach ($attempt in 1..20) { if (Test-Listening 11434) { break }; Start-Sleep -Milliseconds 500 }
        }
        $installed = Get-OllamaModels
        if ($installed -contains $Model) {
            $env:NIRYAT_LLM_PROVIDER = 'ollama'
            $env:NIRYAT_LLM_MODEL = $Model
            Write-Host "[model] $Model writes the answers."
        } else {
            Write-Host "[model] $Model is not installed. Download it once for all stages with: ollama pull $Model"
        }
        if ($installed -contains "${SearchModel}:latest") {
            $env:NIRYAT_EMBEDDER = 'ollama'
            Write-Host "[model] $SearchModel searches in English, Hindi and Tamil."
        } else {
            Write-Host "[model] $SearchModel is not installed. Download it once for all stages with: ollama pull $SearchModel"
        }
    }
    if (Test-Listening 8081) {
        Write-Host '[skip] Something already listens on port 8081. If it is an old rules engine, stop it to use the new one.'
    } else {
        # Windows locks a running jar. A copy keeps the next Maven build working while this one runs.
        Copy-Item $jar 'var\run\rules-engine.jar' -Force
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
    # Ollama starts a process of its own for each model, so stop the whole tree.
    $started | Where-Object { -not $_.HasExited } | ForEach-Object { & taskkill.exe /T /F /PID $_.Id 2>&1 | Out-Null }
}
