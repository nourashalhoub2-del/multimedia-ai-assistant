param([int]$Seconds=60,[string]$BaseUrl='http://127.0.0.1:18000/api/v1',
      [string]$Output='docs/results/phase7d4c1-laptop.json')
$ErrorActionPreference='Stop'
$privacyRows=@()
$privacyWatch=[Diagnostics.Stopwatch]::StartNew()
while($privacyWatch.Elapsed.TotalSeconds -lt $Seconds) {
    $privacyCaps=$null
    try {$privacyCaps=Invoke-RestMethod "$BaseUrl/capabilities" -TimeoutSec 3} catch {}
    $privacyOs=Get-CimInstance Win32_OperatingSystem
    $privacyCpu=Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'"
    $privacyPid=(Get-NetTCPConnection -State Listen -LocalPort ([uri]$BaseUrl).Port | Select-Object -First 1).OwningProcess
    $privacyWorkers=Get-CimInstance Win32_Process | Where-Object {$_.ParentProcessId -eq $privacyPid -or $_.ProcessId -eq $privacyPid}
    $privacyRows+=@{elapsedSeconds=[math]::Round($privacyWatch.Elapsed.TotalSeconds,2);cpuPercent=[double]$privacyCpu.PercentProcessorTime;
        freeRamMiB=[math]::Round($privacyOs.FreePhysicalMemory/1024,1);
        backendAndChildrenMiB=[math]::Round(($privacyWorkers | Measure-Object WorkingSetSize -Sum).Sum/1MB,1);
        pipeline=$privacyCaps.livekit.privacy;apiResponded=($null -ne $privacyCaps)}
    Start-Sleep -Seconds 1
}
@{scope='Single-session local prototype; aggregate metrics only';samples=$privacyRows} |
    ConvertTo-Json -Depth 8 | Set-Content -Encoding utf8 -LiteralPath $Output
Write-Output "Aggregate samples=$($privacyRows.Count) saved; no pixels/credentials logged."
