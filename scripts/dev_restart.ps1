#Requires -Version 5.1
<#
    开发环境一键重启。

    结束占用 8000（FastAPI）和 5173（Vite）的进程，再重新拉起两个服务，
    等后端 /api/health 就绪后打开浏览器。改完后端代码、新增路由，或改了
    vite.config.ts 之后用它，不用再手工去任务管理器里找进程。

    用法：
        .\scripts\dev_restart.ps1                # 前后端都重启
        .\scripts\dev_restart.ps1 -Backend       # 只重启后端
        .\scripts\dev_restart.ps1 -Frontend      # 只重启前端
        .\scripts\dev_restart.ps1 -NoBrowser     # 不自动打开浏览器
        .\scripts\dev_restart.ps1 -Force         # 端口被别的程序占用时也强行结束

    默认只结束命令行里出现 uvicorn / vite / npm 的进程；其他程序占用端口时
    会跳过并提示，避免误杀无关软件。
#>

param(
    [switch]$Backend,
    [switch]$Frontend,
    [switch]$NoBrowser,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$root = Split-Path -Parent $PSScriptRoot
$backendPort = 8000
$frontendPort = 5173

# 不带开关就是两个都重启；带了任一开关就只重启指定的那个。
$both = -not $Backend -and -not $Frontend
$doBackend = $Backend -or $both
$doFrontend = $Frontend -or $both

function Write-Step($text) {
    Write-Host ''
    Write-Host "== $text ==" -ForegroundColor Cyan
}

function Get-PortOwner($port) {
    $connections = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if (-not $connections) { return @() }
    return @($connections | Select-Object -ExpandProperty OwningProcess -Unique)
}

function Get-ProcessCommandLine($processId) {
    try {
        $info = Get-CimInstance Win32_Process -Filter "ProcessId=$processId" -ErrorAction Stop
        return [string]$info.CommandLine
    }
    catch {
        return ''
    }
}

function Stop-ServiceOnPort($port, $label) {
    $owners = Get-PortOwner $port
    if ($owners.Count -eq 0) {
        Write-Host "$label：端口 $port 空闲，无需结束。" -ForegroundColor DarkGray
        return $true
    }

    $stoppedAny = $false
    foreach ($processId in $owners) {
        $commandLine = Get-ProcessCommandLine $processId
        $looksLikeOurs = $commandLine -match 'uvicorn|vite|npm'

        if (-not ($looksLikeOurs -or $Force)) {
            Write-Host "端口 $port 被另一个程序占用（PID $processId），已跳过以免误杀。" -ForegroundColor Yellow
            Write-Host "  命令行：$commandLine" -ForegroundColor DarkGray
            Write-Host "  确认要结束它，请加 -Force 重跑本脚本。" -ForegroundColor DarkGray
            continue
        }

        try {
            $name = (Get-Process -Id $processId -ErrorAction Stop).ProcessName
            Write-Host "结束 $label：$name (PID $processId)" -ForegroundColor DarkGray
            Stop-Process -Id $processId -Force -ErrorAction Stop
            $stoppedAny = $true
        }
        catch {
            Write-Host "无法结束 PID $processId：$($_.Exception.Message)" -ForegroundColor Yellow
        }
    }

    if (-not $stoppedAny) { return $false }

    # 等端口真正释放，否则紧接着启动会撞上 "address already in use"。
    for ($i = 0; $i -lt 20; $i++) {
        Start-Sleep -Milliseconds 250
        if ((Get-PortOwner $port).Count -eq 0) { break }
    }
    return $true
}

function Wait-HttpReady($url, $attempts) {
    for ($i = 0; $i -lt $attempts; $i++) {
        Start-Sleep -Seconds 1
        try {
            $response = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 2
            if ($response.StatusCode -eq 200) { return $true }
        }
        catch {
            # 服务还没起来，继续等。
        }
    }
    return $false
}

function Find-Python {
    foreach ($relative in @('.venv\python.exe', '.venv\Scripts\python.exe')) {
        $candidate = Join-Path $root $relative
        if (Test-Path $candidate) { return $candidate }
    }
    return $null
}

Write-Host ''
Write-Host '  AI 论文阅读器 · 开发环境重启' -ForegroundColor Green
Write-Host "  项目目录：$root" -ForegroundColor DarkGray

Write-Step '结束旧进程'

$backendOk = $true
if ($doBackend) { $backendOk = Stop-ServiceOnPort $backendPort '后端' }
if ($doFrontend) { Stop-ServiceOnPort $frontendPort '前端' | Out-Null }

Write-Step '启动服务'

$backendStarted = $false
if ($doBackend) {
    if (-not $backendOk) {
        Write-Host '后端端口仍被其他程序占用，跳过后端启动。' -ForegroundColor Yellow
    }
    else {
        $python = Find-Python
        if (-not $python) {
            Write-Host '找不到 .venv，请先在项目根目录创建虚拟环境并安装依赖。' -ForegroundColor Red
        }
        else {
            Start-Process -FilePath $python `
                -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--app-dir', '.\backend', '--reload', '--host', '127.0.0.1', '--port', $backendPort) `
                -WorkingDirectory $root
            Write-Host "后端已启动：http://127.0.0.1:$backendPort （新窗口里是它的日志）" -ForegroundColor Green
            $backendStarted = $true
        }
    }
}

$frontendStarted = $false
if ($doFrontend) {
    $npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if (-not $npm) { $npm = Get-Command npm -ErrorAction SilentlyContinue }
    if (-not $npm) {
        Write-Host '找不到 npm，请确认 Node.js 已安装并在 PATH 中。' -ForegroundColor Red
    }
    else {
        # 用 cmd /k 启动，窗口会保留，Vite 的编译输出和错误都看得见。
        Start-Process -FilePath 'cmd.exe' `
            -ArgumentList @('/k', 'npm.cmd run dev') `
            -WorkingDirectory (Join-Path $root 'frontend')
        Write-Host "前端已启动：http://127.0.0.1:$frontendPort （新窗口里是 Vite 日志）" -ForegroundColor Green
        $frontendStarted = $true
    }
}

Write-Step '等待就绪'

if ($backendStarted) {
    if (Wait-HttpReady "http://127.0.0.1:$backendPort/api/health" 60) {
        Write-Host '后端已就绪。' -ForegroundColor Green
    }
    else {
        Write-Host '后端 60 秒内没有响应，请查看它的窗口日志。' -ForegroundColor Yellow
    }
}

if ($frontendStarted) {
    if (Wait-HttpReady "http://127.0.0.1:$frontendPort/" 60) {
        Write-Host '前端已就绪。' -ForegroundColor Green
    }
    else {
        Write-Host '前端 60 秒内没有响应，请查看它的窗口日志。' -ForegroundColor Yellow
    }
}

if (-not $NoBrowser) {
    $target = if ($frontendStarted) { "http://127.0.0.1:$frontendPort" } else { "http://127.0.0.1:$backendPort" }
    Start-Process $target
    Write-Host ''
    Write-Host "浏览器已打开：$target" -ForegroundColor Green
}

Write-Host ''
Write-Host '完成后关闭那两个服务窗口即可停止服务。' -ForegroundColor DarkGray
