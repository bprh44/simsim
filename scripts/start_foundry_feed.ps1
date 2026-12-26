param(
    [int]$Port = 8000,
    [string]$Token = "",
    [switch]$NoTunnel
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$PythonExe = if (Test-Path $VenvPython) { $VenvPython } else { (Get-Command python -ErrorAction Stop).Source }

if ([string]::IsNullOrWhiteSpace($Token)) {
    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    $rng.Dispose()
    $Token = [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")
}

$CloudflaredExe = $null
if (-not $NoTunnel) {
    $cmd = Get-Command cloudflared -ErrorAction SilentlyContinue
    if ($cmd) {
        $CloudflaredExe = $cmd.Source
    } else {
        $localCf = Join-Path $env:LOCALAPPDATA "Programs\cloudflared\cloudflared.exe"
        if (Test-Path $localCf) {
            $CloudflaredExe = $localCf
        } else {
            throw "cloudflared not found on PATH or at $localCf. Run with -NoTunnel or install cloudflared."
        }
    }
}

$ServerProc = $null
$TunnelProc = $null
$TunnelLogOut = $null
$TunnelLogErr = $null

try {
    $env:ROUTE_STUDIO_API_TOKEN = $Token
    Write-Host "Starting Route Studio AIS Foundry feed server on http://127.0.0.1:$Port ..." -ForegroundColor Cyan
    $ServerProc = Start-Process -FilePath $PythonExe `
        -ArgumentList @("-m", "route_studio.feed_server", "--host", "127.0.0.1", "--port", "$Port") `
        -WorkingDirectory $RepoRoot `
        -NoNewWindow `
        -PassThru

    $healthUrl = "http://127.0.0.1:$Port/health"
    $ready = $false
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Milliseconds 250
        if ($ServerProc.HasExited) {
            throw "Feed server exited prematurely with code $($ServerProc.ExitCode)."
        }
        try {
            $resp = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 2
            if ($resp.status -eq "ok") {
                $ready = $true
                break
            }
        } catch {
            # Still starting up
        }
    }
    if (-not $ready) {
        throw "Timed out waiting for $healthUrl"
    }

    $PublicUrl = $null
    if (-not $NoTunnel) {
        Write-Host "Starting Cloudflare Quick Tunnel -> http://127.0.0.1:$Port ..." -ForegroundColor Cyan
        $TunnelLogOut = [System.IO.Path]::GetTempFileName()
        $TunnelLogErr = [System.IO.Path]::GetTempFileName()
        $TunnelProc = Start-Process -FilePath $CloudflaredExe `
            -ArgumentList @("tunnel", "--url", "http://127.0.0.1:$Port", "--no-autoupdate") `
            -RedirectStandardOutput $TunnelLogOut `
            -RedirectStandardError $TunnelLogErr `
            -NoNewWindow `
            -PassThru

        for ($i = 0; $i -lt 60; $i++) {
            Start-Sleep -Milliseconds 500
            if ($TunnelProc.HasExited) {
                $errText = Get-Content -Path $TunnelLogErr -Raw -ErrorAction SilentlyContinue
                throw "cloudflared exited prematurely: $errText"
            }
            $combined = (Get-Content -Path $TunnelLogErr -Raw -ErrorAction SilentlyContinue) + "`n" +
                        (Get-Content -Path $TunnelLogOut -Raw -ErrorAction SilentlyContinue)
            if ($combined -match "(https://[a-z0-9-]+\.trycloudflare\.com)") {
                $PublicUrl = $Matches[1]
                break
            }
        }
        if (-not $PublicUrl) {
            Write-Warning "Could not parse trycloudflare.com URL yet; inspect $TunnelLogErr"
        }
    }

    Write-Host ""
    Write-Host "========================================================================" -ForegroundColor Green
    Write-Host "Route Studio Foundry Feed is LIVE" -ForegroundColor Green
    Write-Host "  Local URL   : http://127.0.0.1:$Port"
    if ($PublicUrl) {
        Write-Host "  Public HTTPS: $PublicUrl" -ForegroundColor Yellow
    }
    Write-Host "  Token       : $Token" -ForegroundColor Yellow
    Write-Host "  Auth Header : Authorization: Bearer $Token"
    Write-Host "             OR X-API-Key: $Token"
    Write-Host "  Endpoints   : /health  /v1/meta  /v1/pings  /v1/pings/flat"
    Write-Host "                /v1/pings/ndjson  /v1/stream/replay  /v1/files  /v1/metrics"
    Write-Host "========================================================================" -ForegroundColor Green
    Write-Host "Press Ctrl+C to stop both server and tunnel."

    while ($true) {
        Start-Sleep -Seconds 1
        if ($ServerProc.HasExited) {
            Write-Warning "Feed server exited with code $($ServerProc.ExitCode)."
            break
        }
        if ($TunnelProc -and $TunnelProc.HasExited) {
            Write-Warning "cloudflared exited with code $($TunnelProc.ExitCode)."
            break
        }
    }
} finally {
    Remove-Item Env:ROUTE_STUDIO_API_TOKEN -ErrorAction SilentlyContinue
    if ($TunnelProc -and -not $TunnelProc.HasExited) {
        Write-Host "Stopping cloudflared ..." -ForegroundColor DarkGray
        Stop-Process -Id $TunnelProc.Id -Force -ErrorAction SilentlyContinue
    }
    if ($ServerProc -and -not $ServerProc.HasExited) {
        Write-Host "Stopping feed server ..." -ForegroundColor DarkGray
        Stop-Process -Id $ServerProc.Id -Force -ErrorAction SilentlyContinue
    }
    if ($TunnelLogOut) { Remove-Item -Path $TunnelLogOut -Force -ErrorAction SilentlyContinue }
    if ($TunnelLogErr) { Remove-Item -Path $TunnelLogErr -Force -ErrorAction SilentlyContinue }
}
