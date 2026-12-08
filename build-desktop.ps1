param(
    # 复用现有 frontend\dist，跳过前端构建。
    [switch]$SkipFrontend,
    # 打完 exe 再用 Inno Setup 生成安装包。
    [switch]$Installer
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "安装运行依赖..."
python -m pip install -r requirements.txt -q
Write-Host "安装打包依赖（PyInstaller，可选，不写入业务运行时）..."
python -m pip install "pyinstaller>=6.0" -q

# 必须每次重建：只检查 dist 是否存在会把改过的界面漏掉，打出带旧 UI 的包。
# 只想复用现有 frontend\dist 时传 -SkipFrontend。
if (-not $SkipFrontend) {
    Write-Host "构建前端..."
    Push-Location frontend
    if (-not (Test-Path "node_modules")) {
        npm install
    }
    npm run build
    Pop-Location
} elseif (-not (Test-Path "frontend\dist\index.html")) {
    Write-Error "指定了 -SkipFrontend，但 frontend\dist\index.html 不存在"
}

if (Test-Path "data\secrets.enc") {
    Write-Host "提示：本机 data\secrets.enc 仅运行时使用，不会打进 exe。"
}

# 上一轮打包可能在 exe 旁留了指向本机 data\ 的目录联接。PyInstaller 清理
# dist 时若顺着联接删下去，真实账本会被一起删掉。先摘联接，只删链接本身。
$staleLink = Join-Path $PSScriptRoot "dist\tallyhold\data"
if (Test-Path $staleLink) {
    $item = Get-Item $staleLink -Force
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        [System.IO.Directory]::Delete($staleLink, $false)
        Write-Host "已摘除上一轮的 data 联接（本机 data\ 未受影响）。"
    } else {
        Write-Error "dist\tallyhold\data 是真实目录而不是联接，请先自行确认内容再删除。"
    }
}

Write-Host "PyInstaller 打包（onedir，不含 data\secrets.enc / data\cards.enc / .local.key / app.db）..."
python -m PyInstaller --noconfirm --clean desktop.spec

$exe = Join-Path $PSScriptRoot "dist\tallyhold\tallyhold.exe"
if (-not (Test-Path $exe)) {
    Write-Error "未找到打包产物"
}
Write-Host "完成：$exe"
Write-Host "首次运行会在 exe 旁创建 data\（密钥与库文件留在本机，不要拷回仓库）。"

# 安装包要在建联接之前生成，否则本机账本会被打进安装包。
if ($Installer) {
    $iscc = @(
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
    ) | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $iscc) {
        Write-Error "未找到 ISCC.exe。先安装 Inno Setup 6：winget install --id JRSoftware.InnoSetup -e"
    }
    Write-Host "生成安装包..."
    & $iscc "installer\tallyhold.iss"
    if ($LASTEXITCODE -ne 0) {
        Write-Error "安装包生成失败（ISCC 退出码 $LASTEXITCODE）"
    }
    Get-ChildItem "dist\installer\*.exe" | ForEach-Object {
        Write-Host ("安装包：{0}  {1:N1} MB" -f $_.FullName, ($_.Length / 1MB))
    }
}

$dataLink = Join-Path $PSScriptRoot "dist\tallyhold\data"
$dataTarget = Join-Path $PSScriptRoot "data"
if ((Test-Path (Join-Path $dataTarget "app.db")) -and -not (Test-Path $dataLink)) {
    cmd /c mklink /J "$dataLink" "$dataTarget" | Out-Null
    Write-Host "已把 exe 旁的 data 联接到本机 data\，继续使用现有账本。"
}
