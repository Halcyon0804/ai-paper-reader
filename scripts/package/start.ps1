#Requires -Version 5.1
<#
    AI 论文阅读器 — 一键启动向导。

    首次运行会引导配置 DeepSeek API Key，并检查 Ollama 与所需模型；
    之后启动后端、托管网页界面并自动打开浏览器。

    加 -Restart 会先结束已在运行的实例再启动，供「重启.bat」使用。
#>

param(
    # 程序已在运行时不再只是打开浏览器，而是结束旧实例后重新启动。
    [switch]$Restart
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$exeName = 'AI_Paper_Reader.exe'
$exe = Join-Path $root $exeName
$envFile = Join-Path $root '.env'
$envTemplate = Join-Path $root '.env.example'

function Write-Section($text) {
    Write-Host ''
    Write-Host "== $text ==" -ForegroundColor Cyan
}

function Get-EnvValue($name) {
    if (-not (Test-Path $envFile)) { return $null }
    foreach ($line in Get-Content -Path $envFile) {
        if ($line -match "^\s*$([regex]::Escape($name))\s*=(.*)$") {
            return $matches[1].Trim()
        }
    }
    return $null
}

function Set-EnvValue($name, $value) {
    $lines = @()
    if (Test-Path $envFile) { $lines = @(Get-Content -Path $envFile) }
    $updated = $false
    $result = @()
    foreach ($line in $lines) {
        if ($line -match "^\s*$([regex]::Escape($name))\s*=") {
            $result += "$name=$value"
            $updated = $true
        }
        else {
            $result += $line
        }
    }
    if (-not $updated) { $result += "$name=$value" }
    Set-Content -Path $envFile -Value $result -Encoding UTF8
}

function Test-OllamaApi {
    try {
        Invoke-WebRequest -Uri 'http://127.0.0.1:11434/api/tags' -UseBasicParsing -TimeoutSec 5 | Out-Null
        return $true
    }
    catch {
        return $false
    }
}

Write-Host ''
Write-Host '  AI 论文阅读器' -ForegroundColor Green
Write-Host '  关闭此窗口即可退出程序。' -ForegroundColor DarkGray

# ---------------------------------------------------------------- 配置

if (-not (Test-Path $envFile)) {
    if (Test-Path $envTemplate) {
        Copy-Item -Path $envTemplate -Destination $envFile
    }
    else {
        Set-Content -Path $envFile -Value @(
            'LLM_PROVIDER=openai_compatible'
            'LLM_MODEL=deepseek-flash'
            'LLM_BASE_URL=https://api.deepseek.com'
            'LLM_API_KEY='
        ) -Encoding UTF8
    }
}

Write-Section '配置'

$port = 8000
$configuredPort = Get-EnvValue 'APP_PORT'
if ($configuredPort -and $configuredPort -match '^\d{2,5}$') {
    $port = [int]$configuredPort
}
$baseUrl = "http://127.0.0.1:$port"

$apiKey = Get-EnvValue 'LLM_API_KEY'
if ([string]::IsNullOrWhiteSpace($apiKey)) {
    Write-Host '解释、总结和论文问答使用 DeepSeek，需要填写 API Key。'
    Write-Host '可直接回车跳过，之后编辑同目录下的 .env 文件补填。' -ForegroundColor DarkGray
    $apiKey = (Read-Host 'DeepSeek API Key').Trim()
    if ($apiKey) {
        Set-EnvValue 'LLM_API_KEY' $apiKey
        Write-Host '已保存 API Key。' -ForegroundColor Green
    }
}
else {
    Write-Host "已配置 DeepSeek API Key（$($apiKey.Substring(0, [Math]::Min(6, $apiKey.Length)))…）。"
}

# ---------------------------------------------------------------- Ollama

Write-Section '本地模型'

$ollama = Get-Command ollama -ErrorAction SilentlyContinue
if (-not $ollama) {
    Write-Host '未检测到 Ollama。论文向量索引需要 Ollama 提供本地 embedding 模型。' -ForegroundColor Yellow
    Write-Host '正在打开下载页面 https://ollama.com/download'
    Start-Process 'https://ollama.com/download'
    Read-Host '安装 Ollama 后按回车继续（直接回车可跳过，但检索与索引不可用）' | Out-Null
    $ollama = Get-Command ollama -ErrorAction SilentlyContinue
}

if ($ollama) {
    if (-not (Test-OllamaApi)) {
        Write-Host '正在启动 Ollama 服务…'
        Start-Process -FilePath 'ollama' -ArgumentList 'serve' -WindowStyle Hidden
        for ($i = 0; $i -lt 15; $i++) {
            Start-Sleep -Seconds 1
            if (Test-OllamaApi) { break }
        }
    }

    if (-not (Test-OllamaApi)) {
        Write-Host 'Ollama 服务未响应，跳过模型检查。' -ForegroundColor Yellow
        Write-Host '现在仍可提问（会改用关键词检索）；启动 Ollama 后，在网页论文库的「本地模型自检」里点「重新检测」即可，不必重启程序。' -ForegroundColor DarkGray
    }
    else {
        $tags = (Invoke-WebRequest -Uri 'http://127.0.0.1:11434/api/tags' -UseBasicParsing -TimeoutSec 10).Content
        if ($tags -notmatch 'qwen3-embedding') {
            Write-Host '正在下载 embedding 模型 qwen3-embedding:0.6b（约 640MB，仅首次需要）…'
            & ollama pull 'qwen3-embedding:0.6b'
        }
        else {
            Write-Host 'embedding 模型 qwen3-embedding:0.6b 已就绪。'
        }

        $translationModel = Get-EnvValue 'TRANSLATION_MODEL'
        $needLocalTranslation = ($translationModel -eq 'qwen3.5:4b')
        if ($needLocalTranslation -and $tags -notmatch 'qwen3.5') {
            Write-Host ''
            Write-Host '本地翻译模型 qwen3.5:4b 约 3.4GB，下载后可离线翻译选中的论文原文。'
            $choice = (Read-Host '是否现在下载本地翻译模型？（y 下载 / n 改用 DeepSeek 翻译）').Trim().ToLower()
            if ($choice -eq 'y') {
                & ollama pull 'qwen3.5:4b'
            }
            else {
                Write-Host '已切换为 DeepSeek 翻译。' -ForegroundColor Yellow
                Set-EnvValue 'TRANSLATION_PROVIDER' 'openai_compatible'
                Set-EnvValue 'TRANSLATION_MODEL' 'deepseek-flash'
                Set-EnvValue 'TRANSLATION_BASE_URL' 'https://api.deepseek.com'
                Set-EnvValue 'TRANSLATION_API_KEY' (Get-EnvValue 'LLM_API_KEY')
            }
        }
    }
}
else {
    Write-Host '未安装 Ollama，已切换为 DeepSeek 翻译。' -ForegroundColor Yellow
    Write-Host '「创建索引」暂不可用，但这不影响提问：系统会改用关键词检索。' -ForegroundColor DarkGray
    Write-Host '需要更准的语义检索时，安装 https://ollama.com/download 并执行：ollama pull qwen3-embedding:0.6b' -ForegroundColor DarkGray
    Set-EnvValue 'TRANSLATION_PROVIDER' 'openai_compatible'
    Set-EnvValue 'TRANSLATION_MODEL' 'deepseek-flash'
    Set-EnvValue 'TRANSLATION_BASE_URL' 'https://api.deepseek.com'
    Set-EnvValue 'TRANSLATION_API_KEY' (Get-EnvValue 'LLM_API_KEY')
}

# ---------------------------------------------------------------- 启动

Write-Section '启动'

if (-not (Test-Path $exe)) {
    Write-Host "找不到 $exeName，请确认压缩包已完整解压。" -ForegroundColor Red
    Read-Host '按回车退出' | Out-Null
    exit 1
}

$running = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
if ($running) {
    if (-not $Restart) {
        Write-Host "端口 $port 已被占用，正在直接打开已有实例。" -ForegroundColor Yellow
        Write-Host '要重新启动它（例如改了配置或程序没反应），请双击「重启.bat」。' -ForegroundColor DarkGray
        Start-Process $baseUrl
        exit 0
    }

    Write-Host "正在结束已运行的程序（端口 $port）…" -ForegroundColor Yellow
    foreach ($processId in @($running | Select-Object -ExpandProperty OwningProcess -Unique)) {
        try {
            $processName = (Get-Process -Id $processId -ErrorAction Stop).ProcessName
            Stop-Process -Id $processId -Force -ErrorAction Stop
            Write-Host "已结束 $processName (PID $processId)" -ForegroundColor DarkGray
        }
        catch {
            Write-Host "无法结束 PID $processId：$($_.Exception.Message)" -ForegroundColor Yellow
        }
    }
    # 等端口释放，否则紧接着启动会撞上 "address already in use"。
    for ($i = 0; $i -lt 20; $i++) {
        Start-Sleep -Milliseconds 250
        if (-not (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)) { break }
    }
}

$process = Start-Process -FilePath $exe -WorkingDirectory $root -NoNewWindow -PassThru

$ready = $false
for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Seconds 1
    try {
        $response = Invoke-WebRequest -Uri "$baseUrl/api/health" -UseBasicParsing -TimeoutSec 2
        if ($response.StatusCode -eq 200) { $ready = $true; break }
    }
    catch {
        Start-Sleep -Milliseconds 200
    }
}

if ($ready) {
    Write-Host ''
    Write-Host "已启动：$baseUrl" -ForegroundColor Green
    Start-Process $baseUrl
    Write-Host '浏览器已打开。保持此窗口开启，关闭窗口即退出程序。' -ForegroundColor DarkGray
    Wait-Process -Id $process.Id
}
else {
    Write-Host '启动失败。请检查同目录下 .env 的配置，或查看上方日志。' -ForegroundColor Red
    Read-Host '按回车退出' | Out-Null
    exit 1
}
