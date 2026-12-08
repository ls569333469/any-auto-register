# 本机统一运行入口：现有数据库、密钥和编译前端，唯一应用端口8000。
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$database = Join-Path $projectRoot 'account_manager.db'
$keyFile = Join-Path $projectRoot '.secrets\credential_key'
foreach ($required in @($python, $database, $keyFile, (Join-Path $projectRoot 'static\index.html'))) {
    if (-not (Test-Path -LiteralPath $required -PathType Leaf)) { throw ('缺少运行文件，未创建替代文件: ' + $required) }
}
if ($env:CREDENTIAL_ENCRYPTION_KEY) { throw '当前统一实例使用既存密钥文件；检测到环境密钥覆盖，未启动' }
$listener = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($listener) {
    try { $status = Invoke-RestMethod 'http://127.0.0.1:8000/api/muse/status' -TimeoutSec 5 }
    catch { throw '8000已占用且无法确认实例身份，未启动重复服务' }
    if ($status.build -ne 'muse-app-v2-p72-20261208' -or $status.p72_release_revision -ne 'p72-v1.30-20261208' -or $status.state_diagnostics_revision -ne 'p64-20261208-r5' -or $status.muse_background_jobs_enabled -ne $false) { throw '8000版本或后台任务配置与本机部署不一致；未启动重复服务' }
    Write-Output ('当前版本已运行: http://127.0.0.1:8000，PID ' + $listener.OwningProcess)
    return
}
$logRoot = Join-Path $projectRoot 'outputs\local-runtime'
New-Item -ItemType Directory -Path $logRoot -Force | Out-Null
$env:HOST = '127.0.0.1'
$env:PORT = '8000'
$env:APP_RELOAD = '0'
$env:MUSE_BACKGROUND_JOBS = '0'
$env:PYTHONUTF8 = '1'
$env:DATABASE_URL = 'sqlite:///' + ($database -replace '\\', '/')
$env:CREDENTIAL_ENCRYPTION_KEY_FILE = $keyFile
$env:APP_ENABLE_SOLVER = '1'
$env:SOLVER_BROWSER_TYPE = 'chrome'
$env:SOLVER_BIND_HOST = '127.0.0.1'
$env:SOLVER_PORT = '8889'
$process = Start-Process -FilePath $python -ArgumentList @('-u', 'main.py') -WorkingDirectory $projectRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logRoot 'service.stdout.log') -RedirectStandardError (Join-Path $logRoot 'service.stderr.log') -PassThru
@{launcher_pid=$process.Id;port=8000;database=$database;build='muse-app-v2-p72-20261208';p72_release_revision='p72-v1.30-20261208';muse_background_jobs=$false;state_diagnostics_revision='p64-20261208-r5'} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $logRoot 'launch.json') -Encoding utf8
Write-Output ('已启动统一实例: http://127.0.0.1:8000，launcher PID ' + $process.Id)
