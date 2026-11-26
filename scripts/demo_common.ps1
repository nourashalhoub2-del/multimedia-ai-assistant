# Shared helpers for demo_start.ps1 / demo_stop.ps1 / demo_check.ps1 (dot-source only).
# Nothing here prints secrets or changes state; callers decide what to start or stop.

$script:RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$script:DemoStateDir = Join-Path $env:TEMP 'viewsense-demo'
$script:DemoStateFile = Join-Path $script:DemoStateDir 'windows.json'
$script:ModelsRoot = 'C:\viewsense-models'

function Invoke-Native {
    # Run a native command without PowerShell 5.1 turning stderr into terminating errors.
    param([Parameter(Mandatory)][scriptblock]$Command)
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = & $Command 2>&1 | ForEach-Object { "$_" }
        return [pscustomobject]@{ ExitCode = $LASTEXITCODE; Output = @($output) }
    } catch {
        return [pscustomobject]@{ ExitCode = 9009; Output = @("$_") }
    } finally {
        $ErrorActionPreference = $previous
    }
}

function Get-DemoPython {
    # The isolated local demo contains OCR, Whisper and Transformers; the repo
    # venv may contain only the API dependencies. Never install or upgrade here.
    $demoPython = Join-Path $script:ModelsRoot 'backend-demo312\Scripts\python.exe'
    if (Test-Path -LiteralPath $demoPython) { return $demoPython }
    $venv = Join-Path $script:RepoRoot 'backend\.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $venv) { return $venv }
    return 'python'
}

function ConvertTo-PsLiteral {
    param([string]$Value)
    return "'" + ($Value -replace "'", "''") + "'"
}

function Test-ViewSenseRepoProcess {
    <#
      Pure decision: is this process one of OUR demo processes (safe to stop without asking)?
      backend   : python/uvicorn serving app.main:app, or a python.exe from this repo's venv
      dashboard : node running Vite from this repo's frontend\dashboard
    #>
    param(
        [ValidateSet('backend', 'dashboard')][string]$Kind,
        [string]$Name,
        [string]$CommandLine,
        [string]$ExecutablePath,
        [string]$RepoRoot = $script:RepoRoot
    )
    $cmd = if ($CommandLine) { $CommandLine.ToLowerInvariant() } else { '' }
    $exe = if ($ExecutablePath) { $ExecutablePath.ToLowerInvariant() } else { '' }
    $root = $RepoRoot.ToLowerInvariant().TrimEnd('\')
    $proc = if ($Name) { $Name.ToLowerInvariant() } else { '' }
    if ($Kind -eq 'backend') {
        if ($proc -notmatch '^(python|pythonw|python3(\.\d+)?|uvicorn)(\.exe)?$') { return $false }
        if ($cmd -match 'uvicorn' -and $cmd -match 'app\.main:app') { return $true }
        return ($root -ne '' -and $exe.StartsWith($root + '\'))
    }
    if ($proc -notmatch '^node(\.exe)?$') { return $false }
    $dashboard = ($root + '\frontend\dashboard').Replace('\', '/')
    return ($cmd.Replace('\', '/') -like "*$dashboard*vite*")
}

function Get-PortOwners {
    # Listening processes on a TCP port, with their parent (uvicorn --reload / npm spawn children).
    param([int]$Port)
    $connections = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
    $seen = @{}
    foreach ($c in $connections) {
        $owningPid = [int]$c.OwningProcess
        if ($owningPid -le 0 -or $seen.ContainsKey($owningPid)) { continue }
        $seen[$owningPid] = $true
        $p = Get-CimInstance Win32_Process -Filter "ProcessId=$owningPid" -ErrorAction SilentlyContinue
        if (-not $p) { continue }
        $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($p.ParentProcessId)" -ErrorAction SilentlyContinue
        [pscustomobject]@{
            Pid = $owningPid
            Name = $p.Name
            CommandLine = $p.CommandLine
            ExecutablePath = $p.ExecutablePath
            ParentPid = if ($parent) { [int]$parent.ProcessId } else { $null }
            ParentName = if ($parent) { $parent.Name } else { $null }
            ParentCommandLine = if ($parent) { $parent.CommandLine } else { $null }
            ParentExecutablePath = if ($parent) { $parent.ExecutablePath } else { $null }
        }
    }
}

function Test-OwnerIsOurs {
    param([ValidateSet('backend', 'dashboard')][string]$Kind, $Owner)
    if (Test-ViewSenseRepoProcess -Kind $Kind -Name $Owner.Name -CommandLine $Owner.CommandLine -ExecutablePath $Owner.ExecutablePath) {
        return $true
    }
    if ($Owner.ParentPid) {
        return (Test-ViewSenseRepoProcess -Kind $Kind -Name $Owner.ParentName -CommandLine $Owner.ParentCommandLine -ExecutablePath $Owner.ParentExecutablePath)
    }
    return $false
}

function Stop-ProcessTree {
    param([int]$ProcessId)
    $null = Invoke-Native { taskkill.exe /PID $ProcessId /T /F }
}

function Get-LanIp {
    $py = Get-DemoPython
    $code = "import sys; sys.path.insert(0, r'$($script:RepoRoot)\scripts'); from lan_network import resolve_lan_ip; ip = resolve_lan_ip(None, echo=lambda *_: None); print(ip or '')"
    $result = Invoke-Native { & $py -c $code }
    $ip = ($result.Output | Select-Object -Last 1)
    if ($result.ExitCode -eq 0 -and $ip -match '^\d{1,3}(\.\d{1,3}){3}$') { return $ip }
    return $null
}

function Test-DockerRunning {
    $docker = Get-Command docker -ErrorAction SilentlyContinue
    if (-not $docker) { return [pscustomobject]@{ Ok = $false; Detail = 'docker CLI not found (install/start Docker Desktop)' } }
    $r = Invoke-Native { docker info --format '{{.ServerVersion}}' }
    if ($r.ExitCode -ne 0) { return [pscustomobject]@{ Ok = $false; Detail = 'Docker engine not running (start Docker Desktop, wait for "Engine running")' } }
    return [pscustomobject]@{ Ok = $true; Detail = "engine $($r.Output | Select-Object -Last 1)" }
}

function Write-AdbCredentialSnippet {
    Write-Host ''
    Write-Host 'Read Session ID + viewer credential from the phone share dialog (USB debugging on):' -ForegroundColor Cyan
    Write-Host @'
  adb shell uiautomator dump /sdcard/viewsense_ui.xml
  adb pull /sdcard/viewsense_ui.xml "$env:TEMP\viewsense_ui.xml"
  $ui = Get-Content -Raw "$env:TEMP\viewsense_ui.xml"
  [regex]::Matches($ui, '[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}') | Select-Object -First 1 -ExpandProperty Value
  [regex]::Matches($ui, 'vs_[A-Za-z0-9_-]+') | Select-Object -First 1 -ExpandProperty Value
  adb shell rm /sdcard/viewsense_ui.xml
  Remove-Item "$env:TEMP\viewsense_ui.xml"
'@
    Write-Host '  Never paste the credential into chat, tickets, logs or commits.' -ForegroundColor DarkGray
}
