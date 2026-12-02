# 历史脚本兼容入口；用户已要求统一到8000，不再创建独立库和8011实例。
param(
    [int]$Port = 8000,
    [string]$DbPath = ""
)

$ErrorActionPreference = "Stop"
if ($Port -ne 8000 -or $DbPath) { throw '旧端口/独立数据库参数已停用，请使用 scripts/start_local_service.ps1' }
& (Join-Path $PSScriptRoot 'start_local_service.ps1')
