# 一键启动：后端 8000 + 前端 5173
# 用法：在本目录执行  powershell -ExecutionPolicy Bypass -File .\start.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

# ---- 1. 找到可用的 Python（优先使用工作区里的实验虚拟环境）----
$python = $env:KAOYAN_PYTHON
if (-not $python) {
    $candidates = @(
        (Join-Path $root '..\.venv-exp4\Scripts\python.exe'),
        (Join-Path $root '.venv\Scripts\python.exe'),
        (Join-Path $root '..\.venv\Scripts\python.exe')
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { $python = (Resolve-Path $c).Path; break }
    }
}
if (-not $python) {
    Write-Host '未找到 Python 虚拟环境，请先创建并安装 backend/requirements.txt。' -ForegroundColor Red
    Write-Host '也可以通过 $env:KAOYAN_PYTHON 指定 python.exe 路径。' -ForegroundColor Yellow
    exit 1
}

# ---- 2. 首次运行：迁移数据库 + 导入示例院校 ----
Write-Host '准备数据库…' -ForegroundColor Cyan
Push-Location (Join-Path $root 'backend')
& $python manage.py migrate --noinput
& $python manage.py load_sample_data
Pop-Location

# ---- 3. 启动本地模型服务（可选，AI 评估需要）----
if (-not (Get-Process ollama -ErrorAction SilentlyContinue)) {
    $ollama = Get-Command ollama -ErrorAction SilentlyContinue
    if ($ollama) {
        Write-Host '启动 Ollama…' -ForegroundColor Cyan
        Start-Process -FilePath $ollama.Source -ArgumentList 'serve' -WindowStyle Hidden
    } else {
        Write-Host '未检测到 Ollama：规则推荐仍可用，AI 评估会提示服务不可用。' -ForegroundColor Yellow
    }
}

# ---- 4. 启动后端与前端 ----
Write-Host '启动 Django（http://127.0.0.1:8000）…' -ForegroundColor Cyan
$backend = Start-Process -FilePath $python `
    -ArgumentList 'manage.py', 'runserver', '127.0.0.1:8000' `
    -WorkingDirectory (Join-Path $root 'backend') -PassThru

Write-Host '启动 Vite（http://127.0.0.1:5173）…' -ForegroundColor Cyan
$frontend = Start-Process -FilePath 'npm.cmd' -ArgumentList 'run', 'dev' `
    -WorkingDirectory (Join-Path $root 'frontend') -PassThru

Start-Sleep -Seconds 5
Start-Process 'http://127.0.0.1:5173'

Write-Host ''
Write-Host '已启动：' -ForegroundColor Green
Write-Host "  前端 http://127.0.0.1:5173"
Write-Host "  后端 http://127.0.0.1:8000"
Write-Host "  进程 后端 PID=$($backend.Id)  前端 PID=$($frontend.Id)"
Write-Host '关闭对应的命令行窗口即可停止服务。' -ForegroundColor DarkGray
