# Pure ASCII PowerShell 5.1 one-click publish script for Game Guides Hub.
# Reads target host/key from deploy/deploy.local.json (gitignored) or CLI params/env vars.
# Syncs server/, web/, and content/ to /data/guide/app without touching /data/guide/data (SQLite DB & secrets).

param(
    [string]$RemoteHost = $env:GUIDE_REMOTE_HOST,
    [string]$KeyPath = $env:GUIDE_SSH_KEY,
    [switch]$RestartService
)

$ErrorActionPreference = "Stop"

$localCfgPath = Join-Path $PSScriptRoot "deploy.local.json"
if (Test-Path $localCfgPath) {
    $cfg = Get-Content -Raw -Path $localCfgPath | ConvertFrom-Json
    if (-not $RemoteHost -and $cfg.remoteHost) { $RemoteHost = $cfg.remoteHost }
    if (-not $KeyPath -and $cfg.keyPath) { $KeyPath = $cfg.keyPath }
}

if (-not $RemoteHost) {
    throw "RemoteHost not set. Copy deploy/deploy.example.json to deploy/deploy.local.json or pass -RemoteHost."
}
if (-not $KeyPath) {
    throw "KeyPath not set. Copy deploy/deploy.example.json to deploy/deploy.local.json or pass -KeyPath."
}

$ssh = "C:\Program Files\Git\usr\bin\ssh.exe"
if (-not (Test-Path $ssh)) {
    $ssh = "$env:SystemRoot\System32\OpenSSH\ssh.exe"
}
if (-not (Test-Path $ssh)) {
    throw "ssh.exe not found."
}

$tar = "C:\Windows\System32\tar.exe"
if (-not (Test-Path $tar)) {
    $tar = "C:\Program Files\Git\usr\bin\tar.exe"
}
if (-not (Test-Path $tar)) {
    throw "tar.exe not found."
}

$projectRoot = Split-Path -Parent $PSScriptRoot
$tmpTar = Join-Path $env:TEMP ("guide-publish-" + [Guid]::NewGuid().ToString("N") + ".tar.gz")

try {
    Write-Host "[1/3] Packing server/, web/, content/ ..."
    Push-Location $projectRoot
    & $tar -czf $tmpTar server web content
    if ($LASTEXITCODE -ne 0) { throw "Failed to create archive." }
    Pop-Location

    Write-Host "[2/3] Uploading archive to $RemoteHost ..."
    $remoteTar = "/tmp/guide-publish.tar.gz"
    $scp = Join-Path (Split-Path -Parent $ssh) "scp.exe"
    & $scp -i $KeyPath -o BatchMode=yes -o ConnectTimeout=10 $tmpTar ("${RemoteHost}:${remoteTar}")
    if ($LASTEXITCODE -ne 0) { throw "SCP upload failed." }

    Write-Host "[3/3] Extracting into /data/guide/app and verifying ..."
    $restartFlag = if ($RestartService) { "1" } else { "0" }
    $remoteScript = @"
set -euo pipefail
sudo mkdir -p /data/guide/app
sudo tar -xzf /tmp/guide-publish.tar.gz -C /data/guide/app
rm -f /tmp/guide-publish.tar.gz
sudo chown -R root:root /data/guide/app
sudo chmod -R a+rX /data/guide/app
if [ "$restartFlag" = "1" ] || systemctl is-active --quiet guide-web.service; then
  sudo systemctl restart guide-web.service
  sleep 1
  systemctl is-active guide-web.service
  curl -fsS http://127.0.0.1:18080/healthz
fi
"@
    $remoteScript | & $ssh -i $KeyPath -o BatchMode=yes -o ConnectTimeout=15 $RemoteHost "tr -d '\r' | bash -s"
    if ($LASTEXITCODE -ne 0) { throw "Remote deployment step failed." }

    Write-Host "Publish complete. Database and secrets in /data/guide/data were preserved."
}
finally {
    if (Test-Path $tmpTar) { Remove-Item -Force $tmpTar -ErrorAction SilentlyContinue }
}
