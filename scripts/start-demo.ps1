$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
$backendDir = Join-Path $repoRoot 'backend'
$frontendDir = Join-Path $repoRoot 'frontend'
$pythonExe = Join-Path $backendDir '.venv\Scripts\python.exe'
$proxyScript = Join-Path $PSScriptRoot 'reverse-proxy.mjs'
$logDir = Join-Path $repoRoot '.demo-logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

$cloudflaredCmd = Get-Command cloudflared -ErrorAction SilentlyContinue
if ($cloudflaredCmd) {
    $cloudflaredExe = $cloudflaredCmd.Source
} else {
    $localExe = Join-Path $env:LOCALAPPDATA 'Programs\cloudflared\cloudflared.exe'
    if (-not (Test-Path $localExe)) {
        throw "cloudflared not found. Install via winget or place cloudflared.exe in $localExe"
    }
    $cloudflaredExe = $localExe
}

Write-Host 'Building frontend for same-origin /api/... proxy...' -ForegroundColor Cyan
Push-Location $frontendDir
npm run build
if ($LASTEXITCODE -ne 0) { Pop-Location; exit $LASTEXITCODE }
Pop-Location

$env:FRONTEND_ORIGIN = 'http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080,http://127.0.0.1:8080'
$env:CORS_ORIGIN_REGEX = '^https://[a-z0-9-]+\.trycloudflare\.com$'

Write-Host 'Starting FastAPI backend on http://127.0.0.1:8000 ...' -ForegroundColor Cyan
Start-Process -FilePath $pythonExe `
    -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000', '--proxy-headers', '--forwarded-allow-ips=*' `
    -WorkingDirectory $backendDir `
    -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $logDir 'backend.out.log') `
    -RedirectStandardError (Join-Path $logDir 'backend.err.log')

Write-Host 'Starting Vite preview frontend on http://127.0.0.1:5173 ...' -ForegroundColor Cyan
Start-Process -FilePath 'cmd.exe' `
    -ArgumentList '/c', 'npx vite preview --host 127.0.0.1 --port 5173 --strictPort' `
    -WorkingDirectory $frontendDir `
    -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $logDir 'frontend.out.log') `
    -RedirectStandardError (Join-Path $logDir 'frontend.err.log')

Write-Host 'Starting Reverse Proxy on http://127.0.0.1:8080 ...' -ForegroundColor Cyan
Start-Process -FilePath 'node.exe' `
    -ArgumentList $proxyScript `
    -WorkingDirectory $repoRoot `
    -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $logDir 'proxy.out.log') `
    -RedirectStandardError (Join-Path $logDir 'proxy.err.log')

Start-Sleep -Seconds 3

Write-Host 'Starting Cloudflare Quick Tunnel for http://127.0.0.1:8080 ...' -ForegroundColor Cyan
Write-Host 'Press Ctrl+C to stop the tunnel, then run .\scripts\stop-demo.ps1 to stop local services.' -ForegroundColor Yellow
& $cloudflaredExe tunnel --no-autoupdate --protocol http2 --url http://127.0.0.1:8080
