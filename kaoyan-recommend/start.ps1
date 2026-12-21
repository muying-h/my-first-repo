# 一键启动：后端 8000 + 前端 5173 + 本地模型（Ollama 可选）
#
# 用法一（推荐）：双击本目录下的「启动.bat」
# 用法二（命令行）：powershell -ExecutionPolicy Bypass -File .\start.ps1
# 只检查环境不启动：powershell -ExecutionPolicy Bypass -File .\start.ps1 -CheckOnly
#
# 首次运行会自动：创建 .venv → 安装后端依赖 → 迁移数据库 → 导入样例院校
#                  → 创建演示审核员（reviewer / Kaoyan@2026）→ 安装前端依赖
#                  → 拉起 Ollama / Django / Vite → 打开浏览器
param([switch]$CheckOnly, [switch]$Stop)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'

function Info($m) { Write-Host "[信息] $m" -ForegroundColor Cyan }
function Ok($m) { Write-Host "[完成] $m" -ForegroundColor Green }
function Warn($m) { Write-Host "[提示] $m" -ForegroundColor Yellow }
function Fail($m) { Write-Host "[错误] $m" -ForegroundColor Red }
function Port-Busy($p) {
    return [bool](Get-NetTCPConnection -State Listen -LocalPort $p -ErrorAction SilentlyContinue)
}
function Stop-Port($p) {
    $conns = Get-NetTCPConnection -State Listen -LocalPort $p -ErrorAction SilentlyContinue
    if (-not $conns) { return 0 }
    $n = 0
    foreach ($c in $conns) {
        try {
            Stop-Process -Id $c.OwningProcess -Force -ErrorAction Stop
            $n++
        }
        catch { }
    }
    return $n
}

if ($Stop) {
    Write-Host ''
    Info '正在停止占用 8000 / 5173 端口的进程…'
    $n1 = Stop-Port 8000
    $n2 = Stop-Port 5173
    if (($n1 + $n2) -eq 0) {
        Warn '没有发现正在监听的进程，服务可能已经停止。'
    }
    else {
        Ok "已停止 $($n1 + $n2) 个进程（8000: $n1，5173: $n2）。"
    }
    Write-Host ''
    exit 0
}

Write-Host ''
Write-Host '  考研院校推荐系统 · 一键启动' -ForegroundColor White
Write-Host '  ---------------------------------------------' -ForegroundColor DarkGray

# ---------- 1. Python ----------
$venvPy = Join-Path $root '.venv\Scripts\python.exe'
$python = $null
if (Test-Path $venvPy) {
    $python = $venvPy
    Info "使用项目虚拟环境：$python"
}
elseif ($env:KAOYAN_PYTHON -and (Test-Path $env:KAOYAN_PYTHON)) {
    $python = $env:KAOYAN_PYTHON
    Info "使用 KAOYAN_PYTHON 指定的解释器：$python"
}
else {
    $sys = Get-Command python -ErrorAction SilentlyContinue
    if (-not $sys) {
        Fail '未找到 Python。请安装 Python 3.12，安装时勾选“Add python.exe to PATH”，然后重新双击启动。'
        exit 1
    }
    if ($CheckOnly) {
        $python = $sys.Source
        Info "尚未创建虚拟环境，将使用系统 Python：$python"
    }
    else {
        Info '首次运行：创建虚拟环境 .venv …'
        & $sys.Source -m venv (Join-Path $root '.venv')
        if (-not (Test-Path $venvPy)) {
            Fail '虚拟环境创建失败。可改用：$env:KAOYAN_PYTHON="C:\Python312\python.exe" 后重试。'
            exit 1
        }
        $python = $venvPy
    }
}

# ---------- 2. 后端依赖 ----------
$marker = Join-Path $root '.venv\.deps_ok'
$needDeps = (-not (Test-Path $marker)) -and ($python -eq $venvPy)
if ($needDeps -and -not $CheckOnly) {
    Info '安装后端依赖（首次约 1—2 分钟，请耐心等待）…'
    & $python -m pip install --disable-pip-version-check -q -r (Join-Path $backend 'requirements.txt')
    if ($LASTEXITCODE -ne 0) {
        Fail '后端依赖安装失败，请检查网络或换用国内镜像后重试。'
        exit 1
    }
    New-Item -ItemType File -Path $marker -Force | Out-Null
}

# ---------- 3. 前端依赖 ----------
$npmCmd = Get-Command npm.cmd -ErrorAction SilentlyContinue
$hasModules = Test-Path (Join-Path $frontend 'node_modules\vite\package.json')
if (-not $npmCmd) {
    Warn '未找到 Node.js（npm）：页面无法启动。请安装 Node.js 20 及以上后重试。'
    Warn '此时仍可直接用接口验证：http://127.0.0.1:8000/api/universities/'
}
elseif (-not $hasModules -and -not $CheckOnly) {
    Info '安装前端依赖（首次约 1—3 分钟）…'
    Push-Location $frontend
    & npm.cmd install --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) {
        Warn '常规安装遇到依赖版本冲突，改用兼容模式重试…'
        & npm.cmd install --no-audit --no-fund --legacy-peer-deps
    }
    Pop-Location
    if ($LASTEXITCODE -ne 0) {
        Fail '前端依赖安装失败，请检查网络后重试。'
        exit 1
    }
}

# ---------- 4. 数据库（幂等） ----------
if (-not $CheckOnly) {
    Info '准备数据库（迁移 + 导入样例院校，可重复执行）…'
    Push-Location $backend
    & $python manage.py migrate --noinput
    if ($LASTEXITCODE -ne 0) {
        Pop-Location
        Fail '数据库迁移失败：请确认后端依赖已完整安装（backend/requirements.txt）。'
        exit 1
    }
    & $python manage.py load_sample_data
    if ($LASTEXITCODE -ne 0) {
        Pop-Location
        Fail '样例数据导入失败，请查看上面的错误信息。'
        exit 1
    }
    # 择校情报演示数据（资格规则/名额/成本/简章变更/同分去向，幂等）
    & $python manage.py load_planning_demo
    if ($LASTEXITCODE -ne 0) {
        Warn '择校情报演示数据未导入；可稍后执行：python manage.py load_planning_demo'
    }
    # 审核台账号：首次自动建 reviewer / Kaoyan@2026，已有审核员则跳过
    & $python manage.py ensure_reviewer
    if ($LASTEXITCODE -ne 0) {
        Warn '演示审核员账号未自动创建；可稍后执行：python manage.py create_reviewer reviewer Kaoyan@2026'
    }
    Pop-Location
}

# ---------- 5. 本地模型 ----------
$ollama = Get-Command ollama -ErrorAction SilentlyContinue
$modelRoot = $env:OLLAMA_MODELS
if (-not $modelRoot) { $modelRoot = Join-Path $env:USERPROFILE '.ollama\models' }
$modelFile = Join-Path $modelRoot 'manifests\registry.ollama.ai\library\qwen2.5\0.5b'
$hasModel = Test-Path $modelFile

if ($ollama) {
    if (-not (Get-Process ollama -ErrorAction SilentlyContinue) -and -not $CheckOnly) {
        Info '启动 Ollama 服务…'
        Start-Process -FilePath $ollama.Source -ArgumentList 'serve' -WindowStyle Hidden
        Start-Sleep -Seconds 3
    }
    if (-not $hasModel) {
        Warn '本地模型 qwen2.5:0.5b 未下载：AI 评估将降级。可执行  ollama pull qwen2.5:0.5b'
        Warn '规则初筛与院校库不依赖模型，仍可正常使用。'
    }
}
else {
    Warn '未检测到 Ollama：规则初筛可用，AI 评估会返回降级结果并给出重试入口。'
}

# ---------- 6. 端口 ----------
$busy8000 = Port-Busy 8000
$busy5173 = Port-Busy 5173

if ($CheckOnly) {
    Write-Host ''
    Write-Host '环境检查结果（未启动任何服务）' -ForegroundColor White
    Write-Host "  Python      : $python"
    Write-Host "  后端依赖    : $(if (-not (Test-Path $venvPy)) { '尚无 .venv（启动时自动创建并安装）' } elseif ($needDeps) { '未安装（启动时自动安装）' } else { '已就绪' })"
    Write-Host "  Node.js     : $(if ($npmCmd) { '已找到' } else { '未找到' })"
    Write-Host "  前端依赖    : $(if ($hasModules) { '已安装' } else { '未安装（启动时自动安装）' })"
    Write-Host "  Ollama 模型 : $(if ($hasModel) { 'qwen2.5:0.5b 已就绪' } else { '未就绪（可选）' })"
    Write-Host "  8000 端口   : $(if ($busy8000) { '已被占用' } else { '空闲' })"
    Write-Host "  5173 端口   : $(if ($busy5173) { '已被占用' } else { '空闲' })"
    Write-Host ''
    Ok '检查完成。双击「启动.bat」即可运行。'
    exit 0
}

if ($busy8000 -and $busy5173) {
    Ok '服务已在运行，直接打开浏览器。'
    Start-Process 'http://127.0.0.1:5173'
    exit 0
}

# ---------- 7. 启动 ----------
if (-not $busy8000) {
    Info '启动 Django（http://127.0.0.1:8000）…'
    Start-Process -FilePath $python `
        -ArgumentList 'manage.py', 'runserver', '127.0.0.1:8000' `
        -WorkingDirectory $backend
}
else {
    Warn '8000 端口已被占用，跳过后端启动（可能已经在运行）。'
}

if (-not $busy5173 -and $npmCmd) {
    Info '启动 Vite（http://127.0.0.1:5173）…'
    Start-Process -FilePath 'npm.cmd' -ArgumentList 'run', 'dev' `
        -WorkingDirectory $frontend
}
elseif ($busy5173) {
    Warn '5173 端口已被占用，跳过前端启动（可能已经在运行）。'
}

Start-Sleep -Seconds 6
Start-Process 'http://127.0.0.1:5173'

Write-Host ''
Ok '已启动，浏览器将打开 http://127.0.0.1:5173'
Write-Host '  前端    http://127.0.0.1:5173' -ForegroundColor DarkGray
Write-Host '  审核台  http://127.0.0.1:5173/review（首次自动建账号 reviewer / Kaoyan@2026）' -ForegroundColor DarkGray
Write-Host '  后端    http://127.0.0.1:8000/api/universities/' -ForegroundColor DarkGray
Write-Host '  停止  关闭新打开的两个命令行窗口，或双击「停止.bat」' -ForegroundColor DarkGray
Write-Host ''
