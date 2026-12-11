$ErrorActionPreference = 'SilentlyContinue'

$ports = @(8080, 5173, 8000)
$pidsToStop = New-Object System.Collections.Generic.HashSet[int]

foreach ($port in $ports) {
    $connections = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($conn in $connections) {
        if ($conn.OwningProcess -gt 0) {
            [void]$pidsToStop.Add([int]$conn.OwningProcess)
        }
    }
}

Get-Process -Name 'cloudflared' -ErrorAction SilentlyContinue | ForEach-Object {
    [void]$pidsToStop.Add($_.Id)
}

if ($pidsToStop.Count -eq 0) {
    Write-Host 'No running BriefReady demo processes found on ports 8000, 5173, 8080, or cloudflared.' -ForegroundColor Gray
    exit 0
}

foreach ($procId in $pidsToStop) {
    try {
        $proc = Get-Process -Id $procId -ErrorAction SilentlyContinue
        if ($proc) {
            Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
            Write-Host "Stopped $($proc.ProcessName) (PID $procId)" -ForegroundColor Green
        }
    } catch {
        Write-Warning "Could not stop PID ${procId}: $_"
    }
}
