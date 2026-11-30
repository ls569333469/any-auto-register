# 启动隔离的代理管理 / Shifter 开发实例：后端 8011。
# 不会占用 8000，也不会停掉 Muse 模拟用的 8010 / 5173。
# 不自动启动 Turnstile Solver。不执行 npm run build。
param(
    [int]$Port = 8011,
    [string]$DbPath = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not $DbPath) {
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $DbPath = Join-Path $env:TEMP "snow-shifter-dev-$stamp.db"
}

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "未找到项目解释器: $python"
}

$absDb = [System.IO.Path]::GetFullPath($DbPath)
$dbUrl = "sqlite:///" + ($absDb -replace "\\", "/")

$env:DATABASE_URL = $dbUrl
$env:HOST = "127.0.0.1"
$env:PORT = "$Port"
$env:APP_RELOAD = "0"
$env:APP_ENABLE_SOLVER = "0"

Write-Host "Shifter / 代理管理隔离实例"
Write-Host "  Python: $python"
Write-Host "  PORT: $Port"
Write-Host "  DATABASE_URL: $dbUrl"
Write-Host "  APP_ENABLE_SOLVER: 0"
Write-Host "请另开前端: 在 frontend 目录执行 npx vite --config vite.config.shifter-dev.ts"
Write-Host "然后打开 http://127.0.0.1:5174/proxies"
Write-Host "不要用 http://127.0.0.1:5173 （那是 Muse 模拟实例，后端 8010 未加载本轮新路由）"

Set-Location $root
& $python main.py
