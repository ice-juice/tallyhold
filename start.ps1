$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
# 浏览器开发启动。桌面模式请用：python desktop.py（不要与本脚本同时抢 8000）

Write-Host "安装 Python 依赖..."
python -m pip install -r requirements.txt -q

if (-not (Test-Path "frontend\dist\index.html")) {
    Write-Host "构建前端..."
    Push-Location frontend
    if (-not (Test-Path "node_modules")) {
        npm install
    }
    npm run build
    Pop-Location
}

New-Item -ItemType Directory -Force -Path "data" | Out-Null
Write-Host "启动服务 http://127.0.0.1:8000"
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
