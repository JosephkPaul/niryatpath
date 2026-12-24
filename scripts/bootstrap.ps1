<#
.SYNOPSIS
  Installs the project-local toolchain into .tools/ and creates the Python environment.

.DESCRIPTION
  Nothing is installed system-wide and no admin rights are needed. Every archive is
  checked against the SHA-256 published by its vendor before it is unpacked.

.EXAMPLE
  .\scripts\bootstrap.ps1            # Python env + Node (Stages 1 and 2)
  .\scripts\bootstrap.ps1 -Shared    # also the AI models and the trade documents, stored once for all stages (8 GB)
  .\scripts\bootstrap.ps1 -Cloud     # also OpenTofu + Databricks CLI (Stage 3)
#>
param(
    [switch]$Cloud,
    [switch]$Shared,
    [switch]$SkipPython
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest is ~10x slower with the progress bar
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Root = Split-Path -Parent $PSScriptRoot
$Tools = Join-Path $Root '.tools'
New-Item -ItemType Directory -Force $Tools | Out-Null

$NodeVersion = '26.15.1'
$TofuVersion = '1.13.12'
$DatabricksVersion = '1.32.0'

function Install-Archive {
    param([string]$Name, [string]$Url, [string]$SumsUrl, [string]$Destination)

    if (Test-Path $Destination) { Write-Host "[skip] $Name already installed"; return }
    $file = Split-Path $Url -Leaf
    $zip = Join-Path $env:TEMP "niryatpath-$file"
    Write-Host "[get ] $Name"
    Invoke-WebRequest -UseBasicParsing $Url -OutFile $zip
    $sumsFile = "$zip.sums"
    Invoke-WebRequest -UseBasicParsing $SumsUrl -OutFile $sumsFile
    $line = Get-Content $sumsFile | Where-Object { $_ -match [regex]::Escape($file) } | Select-Object -First 1
    if (-not $line) { throw "No published checksum found for $file" }
    $expected = ($line -split '\s+')[0].ToLower()
    $actual = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
    if ($expected -ne $actual) { Remove-Item $zip; throw "Checksum mismatch for $file" }

    $staging = "$Destination.partial"
    if (Test-Path $staging) { Remove-Item -Recurse -Force $staging }
    Expand-Archive $zip $staging -Force
    # Some archives wrap everything in one folder; flatten it so paths are predictable.
    $children = @(Get-ChildItem $staging)
    if ($children.Count -eq 1 -and $children[0].PSIsContainer) {
        Move-Item $children[0].FullName $Destination
        Remove-Item -Recurse -Force $staging
    } else {
        Move-Item $staging $Destination
    }
    Remove-Item $zip, $sumsFile
    Write-Host "[ ok ] $Name"
}

Install-Archive "Node.js $NodeVersion" `
    "https://nodejs.org/dist/v$NodeVersion/node-v$NodeVersion-win-x64.zip" `
    "https://nodejs.org/dist/v$NodeVersion/SHASUMS256.txt" `
    (Join-Path $Tools 'node')

if ($Cloud) {
    Install-Archive "OpenTofu $TofuVersion" `
        "https://github.com/opentofu/opentofu/releases/download/v$TofuVersion/tofu_${TofuVersion}_windows_amd64.zip" `
        "https://github.com/opentofu/opentofu/releases/download/v$TofuVersion/tofu_${TofuVersion}_SHA256SUMS" `
        (Join-Path $Tools 'tofu')
    Install-Archive "Databricks CLI $DatabricksVersion" `
        "https://github.com/databricks/cli/releases/download/v$DatabricksVersion/databricks_cli_${DatabricksVersion}_windows_amd64.zip" `
        "https://github.com/databricks/cli/releases/download/v$DatabricksVersion/databricks_cli_${DatabricksVersion}_SHA256SUMS" `
        (Join-Path $Tools 'databricks')
}

if (-not $SkipPython) {
    $uvEnv = Join-Path $Tools 'uv'
    if (-not (Test-Path (Join-Path $uvEnv 'Scripts\uv.exe'))) {
        Write-Host '[get ] uv (Python package manager)'
        & py -3.12 -m venv $uvEnv
        & (Join-Path $uvEnv 'Scripts\python.exe') -m pip install --quiet --disable-pip-version-check uv
        if ($LASTEXITCODE -ne 0) { throw 'uv installation failed' }
    }
    Write-Host '[sync] Python workspace'
    & (Join-Path $uvEnv 'Scripts\uv.exe') sync --project $Root --all-packages --all-extras --python 3.12
    if ($LASTEXITCODE -ne 0) { throw 'uv sync failed' }
}

if ($Shared) {
    if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
        throw 'Ollama is missing. It runs the AI models on this computer. Install it with: winget install Ollama.Ollama'
    }
    $env:PYTHONUTF8 = '1'
    $steps = [ordered]@{
        'Model that answers, hears and reads documents (6.1 GB)' = { & ollama pull gemma4:e4b-it-qat }
        'Model that searches in three languages (1.2 GB)'        = { & ollama pull bge-m3 }
        'Trade documents'                                        = { & "$Root\.venv\Scripts\tradecore.exe" library fetch }
        'Passages of the trade documents'                        = { & "$Root\.venv\Scripts\tradecore.exe" library build }
        'Search index of the passages (about ten minutes)'      = { & "$Root\.venv\Scripts\niryat.exe" index-library }
    }
    foreach ($name in $steps.Keys) {
        Write-Host "[get ] $name"
        & $steps[$name]
        if ($LASTEXITCODE -ne 0) { throw "$name failed" }
    }
}

Write-Host ''
Write-Host 'Toolchain ready. Next: .\run.cmd'
