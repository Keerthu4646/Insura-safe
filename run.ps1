<#
.SYNOPSIS
  InsuraSafe local runner for Windows PowerShell.

.EXAMPLE
  .\run.ps1 up        # build & start everything (first run: 10-20 min)
  .\run.ps1 status    # container health
  .\run.ps1 logs policy-service
  .\run.ps1 test      # end-to-end smoke test (needs Python 3.10+)
  .\run.ps1 down      # stop (keeps data)
  .\run.ps1 reset     # stop and DELETE all local data
#>
param(
  [Parameter(Position = 0)][ValidateSet("up", "down", "status", "logs", "test", "reset", "open")][string]$Command = "up",
  [Parameter(Position = 1)][string]$Service = ""
)
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
$compose = @("compose", "-f", "infrastructure/docker-compose.yml", "--env-file", "infrastructure/.env")

function Assert-Docker {
  if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Host "Docker is not installed. Install Docker Desktop for Windows: https://www.docker.com/products/docker-desktop/" -ForegroundColor Red; exit 1
  }
  docker info *> $null
  if ($LASTEXITCODE -ne 0) { Write-Host "Docker Desktop is not running. Start it and wait until it says 'Engine running'." -ForegroundColor Red; exit 1 }
}

function Ensure-Env {
  if (-not (Test-Path "infrastructure/.env")) {
    Copy-Item "infrastructure/.env.example" "infrastructure/.env"
    Write-Host "Created infrastructure/.env from the example (edit it to add Azure AI Foundry keys)." -ForegroundColor Yellow
  }
}

function Wait-Healthy {
  Write-Host "Waiting for the API gateway and services to become ready..." -NoNewline
  for ($i = 0; $i -lt 120; $i++) {
    try {
      $r = Invoke-WebRequest -Uri "http://localhost:8000/v1/products" -UseBasicParsing -TimeoutSec 3
      if ($r.StatusCode -eq 200 -and $r.Content.Length -gt 1000) { Write-Host " ready." -ForegroundColor Green; return }
    } catch { }
    Write-Host "." -NoNewline; Start-Sleep -Seconds 5
  }
  Write-Host ""; Write-Host "Still starting. Check: .\run.ps1 status   and   .\run.ps1 logs <service>" -ForegroundColor Yellow
}

switch ($Command) {
  "up" {
    Assert-Docker; Ensure-Env
    docker @compose up -d --build
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Wait-Healthy
    Write-Host ""
    Write-Host "InsuraSafe is running:" -ForegroundColor Cyan
    Write-Host "  App (customer + admin)   http://localhost:3000"
    Write-Host "  API gateway              http://localhost:8000/v1/products"
    Write-Host "  E-mails (Mailpit)        http://localhost:8025"
    Write-Host "  Login: customer@insurasafe.local / admin@insurasafe.local  password InsuraSafe@2026"
  }
  "down"   { Assert-Docker; docker @compose down }
  "reset"  { Assert-Docker; docker @compose down -v; Write-Host "All local data deleted." -ForegroundColor Yellow }
  "status" { Assert-Docker; docker @compose ps --format "table {{.Service}}`t{{.Status}}" }
  "logs"   { Assert-Docker; if ($Service) { docker @compose logs -f --tail 200 $Service } else { docker @compose logs -f --tail 50 } }
  "open"   { Start-Process "http://localhost:3000" }
  "test" {
    $py = Get-Command python -ErrorAction SilentlyContinue
    if (-not $py) { $py = Get-Command py -ErrorAction SilentlyContinue }
    if (-not $py) { Write-Host "Install Python 3.10+ from python.org (tick 'Add python.exe to PATH')." -ForegroundColor Red; exit 1 }
    & $py.Source -m pip install --quiet httpx
    & $py.Source tests/e2e/smoke_test.py --base http://localhost:8000
  }
}
