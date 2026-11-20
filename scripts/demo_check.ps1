<#
.SYNOPSIS
  Read-only readiness table for the local ViewSense demo.

.DESCRIPTION
  Checks (nothing is started, stopped or written):
    Docker engine, LiveKit container, backend /health, /capabilities states,
    model folders under C:\viewsense-models, Android phone in "flutter devices".

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\demo_check.ps1
#>
[CmdletBinding()]
param(
    [string]$ApiBase = 'http://127.0.0.1:8000/api/v1',
    [switch]$SkipFlutter
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'demo_common.ps1')

$rows = New-Object System.Collections.Generic.List[object]
function Add-Row([string]$Check, [string]$Status, [string]$Detail) {
    $rows.Add([pscustomobject]@{ Check = $Check; Status = $Status; Detail = $Detail })
}

# Docker + LiveKit
$docker = Test-DockerRunning
Add-Row 'Docker' ($(if ($docker.Ok) { 'OK' } else { 'MISSING' })) $docker.Detail
if ($docker.Ok) {
    $ps = Invoke-Native { docker ps --filter 'name=viewsense-livekit' --format '{{.Status}}' }
    $status = ($ps.Output | Where-Object { $_ } | Select-Object -First 1)
    Add-Row 'LiveKit container' ($(if ($status -match '^Up') { 'OK' } else { 'MISSING' })) ($(if ($status) { $status } else { 'viewsense-livekit not running' }))
} else {
    Add-Row 'LiveKit container' 'SKIP' 'Docker not running'
}

# Backend
$caps = $null
try {
    $health = Invoke-RestMethod -Uri "$ApiBase/health" -TimeoutSec 3
    Add-Row 'Backend /health' 'OK' "$($health.service) $($health.version) ($($health.environment))"
    try { $caps = Invoke-RestMethod -Uri "$ApiBase/capabilities" -TimeoutSec 5 } catch { $caps = $null }
} catch {
    Add-Row 'Backend /health' 'MISSING' "no answer at $ApiBase/health"
}
if ($caps) {
    Add-Row 'Streaming' ($(if ($caps.media_streaming_enabled) { 'ON' } else { 'OFF' })) 'MEDIA_STREAMING_ENABLED'
    Add-Row 'Frame analysis' ($(if ($caps.frame_ingestion_enabled) { 'ON' } else { 'OFF' })) 'FRAME_INGESTION_ENABLED'
    Add-Row 'Voice questions' ($(if ($caps.voice_questions_enabled) { 'ON' } else { 'OFF' })) 'VOICE_QUESTIONS_ENABLED'
    Add-Row 'Answers' 'INFO' "$($caps.answer_provider)"
    foreach ($c in @(@('Objects', 'object_detection'), @('OCR', 'ocr'), @('Speech-to-text', 'speech_to_text'), @('Text-to-speech', 'text_to_speech'))) {
        $component = $caps.($c[1])
        if ($component) {
            $detail = $component.provider + $(if ($component.reason) { " ($($component.reason))" } else { '' })
            Add-Row $c[0] ([string]$component.state) $detail
        }
    }
} elseif ($rows | Where-Object { $_.Check -eq 'Backend /health' -and $_.Status -eq 'OK' }) {
    Add-Row 'Capabilities' 'MISSING' 'GET /capabilities failed'
}

# Model folders (presence only; nothing is read or loaded)
foreach ($m in @('yolo11n.onnx', 'ocr', 'openclip', 'smolvlm-256m-instruct', 'faster-whisper-tiny')) {
    $path = Join-Path $ModelsRoot $m
    Add-Row "Model $m" ($(if (Test-Path -LiteralPath $path) { 'yes' } else { 'no' })) $path
}

# Phone
if ($SkipFlutter) {
    Add-Row 'Phone (flutter)' 'SKIP' '-SkipFlutter'
} elseif (-not (Get-Command flutter -ErrorAction SilentlyContinue)) {
    Add-Row 'Phone (flutter)' 'MISSING' 'flutter not on PATH'
} else {
    $fd = Invoke-Native { flutter devices --machine }
    $phones = @()
    try {
        $json = ($fd.Output -join "`n")
        $start = $json.IndexOf('[')
        if ($start -ge 0) {
            $phones = @(($json.Substring($start) | ConvertFrom-Json) | Where-Object { "$($_.targetPlatform)" -like 'android*' })
        }
    } catch { $phones = @() }
    if ($phones.Count -gt 0) {
        Add-Row 'Phone (flutter)' 'OK' (($phones | ForEach-Object { "$($_.name) [$($_.id)]" }) -join '; ')
    } else {
        Add-Row 'Phone (flutter)' 'MISSING' 'no Android device (USB debugging on? cable connected?)'
    }
}

$rows | Format-Table -AutoSize -Wrap
