param(
    [switch]$EnablePrototype,
    [switch]$RegistryAudit,
    [int]$Port = 18000,
    [string]$Launcher = 'C:\viewsense-models\backend-demo312\start-viewsense-stable-bilingual.cmd'
)
$ErrorActionPreference = 'Stop'
$privacyRoot = Split-Path -Parent $PSScriptRoot
$env:BACKEND_LIVE_ANONYMIZATION_ENABLED = if ($EnablePrototype) {'true'} else {'false'}
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
Set-Location $privacyRoot
if (-not $EnablePrototype -and -not $RegistryAudit) { & $Launcher; exit $LASTEXITCODE }
# Keep the validated local settings, but isolate transport from ordinary demos.
# The temporary launcher never contains copied literal credentials or media.
$privacyText=[IO.File]::ReadAllText($Launcher)
if($privacyText -match '(?im)^\s*set\s+"?\w*(API_KEY|SECRET|PASSWORD|TOKEN|DSN|DATABASE_URL)\w*\s*=') {
    throw 'Launcher contains credential assignments; refusing to copy it.'
}
$privacyLines=$privacyText -split "`r?`n"
$privacyLaunches=@($privacyLines | Where-Object {$_ -match '-m uvicorn '})
if($privacyLaunches.Count -ne 1) {throw 'Expected one validated uvicorn command'}
$privacyText=$privacyText.Replace('%~dp0',((Split-Path -Parent $Launcher)+'\'))
if($RegistryAudit) {
    $privacyCommand='set "PYTHONPATH='+$privacyRoot+'\backend"'+"`r`n"+'"'+(Split-Path -Parent $Launcher)+'\Scripts\python.exe" -B "'+$privacyRoot+'\scripts\inspect_backend_privacy_registry.py"'
    $privacyText=[regex]::Replace($privacyText,'(?m)^.*-m uvicorn .*$',[Text.RegularExpressions.MatchEvaluator]{param($match) $privacyCommand})
} else {
    $privacyText=$privacyText -replace '--port 8000',"--port $Port"
    $privacyText=$privacyText -replace '(?m)^(.*-m uvicorn .*)$',('set "BACKEND_LIVE_ANONYMIZATION_ENABLED=true"'+"`r`n"+'$1')
}
$privacyTemporary=Join-Path $privacyRoot ('tmp\privacy-launch-'+[guid]::NewGuid().ToString('N')+'.cmd')
try {
    [IO.File]::WriteAllText($privacyTemporary,$privacyText)
    & $privacyTemporary
    $privacyExit=$LASTEXITCODE
} finally {Remove-Item -LiteralPath $privacyTemporary -ErrorAction SilentlyContinue}
exit $privacyExit
