<#
.SYNOPSIS
  Stop the local ViewSense demo started by demo_start.ps1 and restore safe defaults.

.DESCRIPTION
  1. Closes the backend and dashboard windows recorded by demo_start.ps1 (whole process tree),
     then stops any remaining listener on :8000 / :5173 ONLY if it is this repo's backend/Vite.
  2. python scripts/sync_backend_livekit_env.py --streaming off
  3. Resets local voice/vision gates in the root .env (scripts/demo_env_reset.py):
       VOICE_QUESTIONS_ENABLED=false, STT_PROVIDER=none, VLM_PROVIDER=mock,
       FRAME_INGESTION_ENABLED=false, LIVEKIT_FRAME_SAMPLER_ENABLED=false
     Only those keys are edited; changes are printed (no secrets).

  The LiveKit container is left running (stop it with "docker compose down" in livekit/ if wanted).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\demo_stop.ps1
#>
[CmdletBinding()]
param([string]$LanIp)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'demo_common.ps1')

$failed = $false
function Ok([string]$Message) { Write-Host "OK    $Message" -ForegroundColor Green }
function Warn([string]$Message) { Write-Host "WARN  $Message" -ForegroundColor Yellow }

Write-Host "ViewSense demo stop  (repo: $RepoRoot)" -ForegroundColor Cyan

# 1. Windows / processes -------------------------------------------------------------------
if (Test-Path -LiteralPath $DemoStateFile) {
    $state = Get-Content -Raw -LiteralPath $DemoStateFile | ConvertFrom-Json
    foreach ($entry in @(@('backend', $state.backend_pid), @('dashboard', $state.dashboard_pid))) {
        $name = $entry[0]; $windowPid = [int]$entry[1]
        $proc = Get-Process -Id $windowPid -ErrorAction SilentlyContinue
        if ($proc -and $proc.ProcessName -eq 'powershell') {
            Stop-ProcessTree -ProcessId $windowPid
            Ok "Closed $name window (PID $windowPid)"
        } else {
            Write-Host "..    $name window (PID $windowPid) already closed"
        }
    }
    Remove-Item -LiteralPath $DemoStateFile -Force
} else {
    Write-Host '..    No windows recorded by demo_start.ps1'
}

Start-Sleep -Milliseconds 500
foreach ($spec in @(@('backend', 8000), @('dashboard', 5173))) {
    foreach ($owner in @(Get-PortOwners -Port $spec[1])) {
        if (Test-OwnerIsOurs -Kind $spec[0] -Owner $owner) {
            Stop-ProcessTree -ProcessId $owner.Pid
            Ok "Stopped leftover ViewSense $($spec[0]) on :$($spec[1]) (PID $($owner.Pid))"
        } else {
            Warn "Port $($spec[1]) is used by $($owner.Name) (PID $($owner.Pid)); not ViewSense, left running."
        }
    }
}

# 2. Streaming off -------------------------------------------------------------------------
$py = Get-DemoPython
$syncArgs = @((Join-Path $RepoRoot 'scripts\sync_backend_livekit_env.py'), '--streaming', 'off')
if ($LanIp) { $syncArgs += @('--lan-ip', $LanIp) }
$sync = Invoke-Native { & $py @syncArgs }
$sync.Output | Where-Object { $_ -match '^(OK|WARNING|MISSING|ERROR)|MEDIA_STREAMING_ENABLED' } | ForEach-Object { Write-Host "      $_" }
if ($sync.ExitCode -ne 0) { Warn 'sync_backend_livekit_env.py --streaming off failed (see above).'; $failed = $true }
else { Ok 'Streaming off (MEDIA_STREAMING_ENABLED=false)' }

# 3. Voice / vision gates ------------------------------------------------------------------
$reset = Invoke-Native { & $py (Join-Path $RepoRoot 'scripts\demo_env_reset.py') }
$reset.Output | ForEach-Object { Write-Host "      $_" }
if ($reset.ExitCode -ne 0) { Warn 'demo_env_reset.py failed (see above).'; $failed = $true }

Write-Host ''
Write-Host 'LiveKit container left running. To stop it: cd livekit; docker compose down' -ForegroundColor DarkGray
if ($failed) { exit 1 }
