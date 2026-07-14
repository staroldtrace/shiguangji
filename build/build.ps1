# 拾光集 构建脚本 (Windows)
# 用法: powershell -File build.ps1

Write-Host "=== 拾光集 构建脚本 ===" -ForegroundColor Cyan

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectDir = Split-Path -Parent $ScriptDir
$BuildDir = "$ScriptDir\output"

# 清理旧构建
if (Test-Path $BuildDir) {
    Write-Host "清理旧构建..." -ForegroundColor Yellow
    Remove-Item -Recurse -Force $BuildDir
}
New-Item -ItemType Directory -Force -Path $BuildDir | Out-Null

# 安装依赖
Write-Host "安装 Python 依赖..." -ForegroundColor Cyan
pip install -r "$ProjectDir\requirements.txt"
if ($LASTEXITCODE -ne 0) {
    Write-Host "依赖安装失败！" -ForegroundColor Red
    exit 1
}

# PyInstaller 打包
Write-Host "PyInstaller 打包中..." -ForegroundColor Cyan
Push-Location $ScriptDir
pyinstaller --clean --noconfirm build.spec
Pop-Location
if ($LASTEXITCODE -ne 0) {
    Write-Host "打包失败！" -ForegroundColor Red
    exit 1
}

# 复制额外文件到输出目录
Write-Host "复制附加文件..." -ForegroundColor Cyan
Copy-Item "$ProjectDir\LICENSE.txt" "$BuildDir\" -ErrorAction SilentlyContinue

Write-Host ""
Write-Host "========== 构建完成 ==========" -ForegroundColor Green
Write-Host "输出目录: $BuildDir" -ForegroundColor Green
Write-Host "可执行文件: $BuildDir\Shiguangji.exe" -ForegroundColor Green
