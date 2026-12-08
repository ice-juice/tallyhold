$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "安装运行依赖..."
python -m pip install -r requirements.txt -q
Write-Host "安装打包依赖（PyInstaller，可选，不写入业务运行时）..."
python -m pip install "pyinstaller>=6.0" -q

if (-not (Test-Path "frontend\dist\index.html")) {
    Write-Host "构建前端..."
    Push-Location frontend
    if (-not (Test-Path "node_modules")) {
        npm install
    }
    npm run build
    Pop-Location
}

if (Test-Path "data\secrets.enc") {
    Write-Host "提示：本机 data\secrets.enc 仅运行时使用，不会打进 exe。"
}

Write-Host "PyInstaller 打包（onedir，不含 data\secrets.enc / data\cards.enc / .local.key / app.db）..."
python -m PyInstaller --noconfirm --clean desktop.spec

$exe = Join-Path $PSScriptRoot "dist\tallyhold\tallyhold.exe"
if (Test-Path $exe) {
    Write-Host "完成：$exe"
    Write-Host "首次运行会在 exe 旁创建 data\（密钥与库文件留在本机，不要拷回仓库）。"
    $dataLink = Join-Path $PSScriptRoot "dist\tallyhold\data"
    $dataTarget = Join-Path $PSScriptRoot "data"
    if ((Test-Path (Join-Path $dataTarget "app.db")) -and -not (Test-Path $dataLink)) {
        cmd /c mklink /J "$dataLink" "$dataTarget" | Out-Null
        Write-Host "已把 exe 旁的 data 联接到本机 data\，继续使用现有账本。"
    }
} else {
    Write-Error "未找到打包产物"
}
