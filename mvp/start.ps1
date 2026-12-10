# 一键启动（Windows PowerShell）
# 优先用 mvp/.venv，其次复用上级 .vendor 依赖目录
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$venvPython = Join-Path $here ".venv\Scripts\python.exe"
$vendor = Join-Path (Split-Path $here -Parent) ".vendor"

if (Test-Path $venvPython) {
    & $venvPython (Join-Path $here "run.py")
    exit $LASTEXITCODE
}

if (Test-Path $vendor) {
    $env:PYTHONPATH = $vendor
    Write-Host "using vendor deps: $vendor"
    python (Join-Path $here "run.py")
    exit $LASTEXITCODE
}

Write-Host "未找到依赖。请先执行：python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt" -ForegroundColor Yellow
exit 1
