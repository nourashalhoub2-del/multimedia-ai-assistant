<#
.SYNOPSIS
  One-click local ViewSense demo start (Windows): LiveKit + streaming env + backend + dashboard.

.DESCRIPTION
  1. Checks Docker is running (clear message if not).
  2. docker compose up -d in livekit/.
  3. python scripts/sync_backend_livekit_env.py --streaming on.
     With -Vision, then enables frame ingest + the LiveKit sampler in the local root .env.
  4. Frees port 8000 only if the listener is this repo's uvicorn/python backend; asks before stopping anything else.
  5. Opens two new windows: backend (uvicorn 0.0.0.0:8000) and dashboard (npm run dev).
  6. Prints the flutter run command with the detected LAN IP and the adb credential snippet.

  Undo with scripts/demo_stop.ps1. See docs/RUNBOOK-local-demo.md.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\demo_start.ps1
  powershell -ExecutionPolicy Bypass -File scripts\demo_start.ps1 -Vision
  powershell -ExecutionPolicy Bypass -File scripts\demo_start.ps1 -LanIp 192.168.1.20 -Device R58N12345
#>
[CmdletBinding()]
param(
    [string]$LanIp,
    [string]$Device = '<device>',
    [switch]$Vision
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'demo_common.ps1')

function Fail([string]$Message) {
    Write-Host "STOP  $Message" -ForegroundColor Red
    exit 1
}
function Ok([string]$Message) { Write-Host "OK    $Message" -ForegroundColor Green }
function Info([string]$Message) { Write-Host "..    $Message" }

Write-Host "ViewSense demo start  (repo: $RepoRoot)" -ForegroundColor Cyan

# 1. Docker -------------------------------------------------------------------------------
$docker = Test-DockerRunning
if (-not $docker.Ok) { Fail $docker.Detail }
Ok "Docker $($docker.Detail)"

# 2. LiveKit -------------------------------------------------------------------------------
$livekitDir = Join-Path $RepoRoot 'livekit'
if (-not (Test-Path -LiteralPath (Join-Path $livekitDir 'docker-compose.yml'))) {
    Fail 'livekit\docker-compose.yml missing. Run once: python scripts\livekit_lan_setup.py'
}
Push-Location $livekitDir
try {
    $up = Invoke-Native { docker compose up -d }
} finally {
    Pop-Location
}
if ($up.ExitCode -ne 0) {
    $up.Output | Select-Object -Last 5 | ForEach-Object { Write-Host "      $_" }
    Fail 'docker compose up -d failed in livekit/ (see above; reserved UDP port? run livekit_lan_setup.py --force).'
}
Ok 'LiveKit container up (docker compose up -d)'

# 3. Streaming env -------------------------------------------------------------------------
$py = Get-DemoPython
$syncArgs = @((Join-Path $RepoRoot 'scripts\sync_backend_livekit_env.py'), '--streaming', 'on')
if ($LanIp) { $syncArgs += @('--lan-ip', $LanIp) }
$sync = Invoke-Native { & $py @syncArgs }
# The sync script redacts LIVEKIT_API_SECRET itself; show only its OK/WARNING/MISSING lines.
$sync.Output | Where-Object { $_ -match '^(OK|WARNING|MISSING|ERROR|LAN IP)' } | ForEach-Object { Write-Host "      $_" }
if ($sync.ExitCode -ne 0) { Fail 'sync_backend_livekit_env.py --streaming on failed (see above).' }
if ($Vision) {
    $vision = Invoke-Native { & $py (Join-Path $RepoRoot 'scripts\demo_env_reset.py') --vision-on }
    $vision.Output | ForEach-Object { Write-Host "      $_" }
    if ($vision.ExitCode -ne 0) { Fail 'Could not enable local vision gates (see above).' }
    Ok 'Root .env: streaming on, frame ingest + sampler on (-Vision)'
} else {
    Ok 'Root .env: streaming on, frame ingest + sampler off (pass -Vision to enable)'
}

# 4. Port 8000 -----------------------------------------------------------------------------
foreach ($owner in @(Get-PortOwners -Port 8000)) {
    if (Test-OwnerIsOurs -Kind backend -Owner $owner) {
        Info "Port 8000: stopping previous ViewSense backend (PID $($owner.Pid), $($owner.Name))"
        $target = if ($owner.ParentPid -and (Test-ViewSenseRepoProcess -Kind backend -Name $owner.ParentName -CommandLine $owner.ParentCommandLine -ExecutablePath $owner.ParentExecutablePath)) { $owner.ParentPid } else { $owner.Pid }
        Stop-ProcessTree -ProcessId $target
    } else {
        Write-Host "WARN  Port 8000 is used by another program: $($owner.Name) (PID $($owner.Pid))" -ForegroundColor Yellow
        $answer = Read-Host '      Stop it? [y/N]'
        if ($answer -notmatch '^(y|yes)$') { Fail 'Port 8000 is busy. Free it, then rerun.' }
        Stop-ProcessTree -ProcessId $owner.Pid
    }
}
Start-Sleep -Milliseconds 500
if (@(Get-PortOwners -Port 8000).Count -gt 0) { Fail 'Port 8000 is still in use.' }
Ok 'Port 8000 free'

# 5. Backend + dashboard windows ------------------------------------------------------------
$backendDir = Join-Path $RepoRoot 'backend'
$dashboardDir = Join-Path $RepoRoot 'frontend\dashboard'
if (-not (Test-Path -LiteralPath (Join-Path $dashboardDir 'node_modules'))) {
    Fail 'frontend\dashboard\node_modules missing. Run "npm ci" in frontend\dashboard once, then rerun.'
}

$backendCmd = "`$Host.UI.RawUI.WindowTitle = 'ViewSense backend'; Set-Location -LiteralPath $(ConvertTo-PsLiteral $backendDir); & $(ConvertTo-PsLiteral $py) -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers"
$dashboardCmd = "`$Host.UI.RawUI.WindowTitle = 'ViewSense dashboard'; Set-Location -LiteralPath $(ConvertTo-PsLiteral $dashboardDir); npm run dev"

$backendWin = Start-Process powershell.exe -ArgumentList @('-NoExit', '-NoProfile', '-Command', $backendCmd) -PassThru
$dashboardWin = Start-Process powershell.exe -ArgumentList @('-NoExit', '-NoProfile', '-Command', $dashboardCmd) -PassThru

New-Item -ItemType Directory -Force -Path $DemoStateDir | Out-Null
[pscustomobject]@{
    repo = $RepoRoot
    started = (Get-Date).ToString('o')
    backend_pid = $backendWin.Id
    dashboard_pid = $dashboardWin.Id
} | ConvertTo-Json | Set-Content -LiteralPath $DemoStateFile -Encoding UTF8
Ok "Backend window PID $($backendWin.Id), dashboard window PID $($dashboardWin.Id)"

# 6. Phone instructions ---------------------------------------------------------------------
$ip = if ($LanIp) { $LanIp } else { Get-LanIp }
if (-not $ip) { $ip = '<LAN_IP>'; Write-Host 'WARN  Could not detect the LAN IP; pass -LanIp.' -ForegroundColor Yellow }

Write-Host ''
Write-Host 'Phone (same Wi-Fi):' -ForegroundColor Cyan
Write-Host "  1. In the phone browser open  http://${ip}:8000/api/v1/health"
Write-Host '  2. Then from a new terminal:'
Write-Host "     cd frontend\mobile_flutter"
Write-Host "     flutter run -d $Device --dart-define=VIEWSENSE_API_BASE_URL=http://${ip}:8000/api/v1/"
Write-Host "  3. Dashboard: http://localhost:5173  (paste Session ID + viewer credential, Connect)"
Write-AdbCredentialSnippet
Write-Host ''
Write-Host 'Check readiness: scripts\demo_check.ps1    Stop everything: scripts\demo_stop.ps1' -ForegroundColor Cyan
