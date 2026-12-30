<#
天猫精灵「一条命令」自动登录 + 自动过滑块 + 自动取凭证（authInfo）

做的事情（全部自动，只有短信验证码需要你从手机上看一眼）：
1. 确保雷电模拟器在跑、adb 连上；
2. 若 App 已登录，直接跳到第 7 步；
3. 否则打开天猫精灵 App，填手机号并下发短信验证码（对应 App 的「手机号登录」）；
4. 你输入收到的验证码（或用 -Code 直接给），脚本自动填入并提交；
5. 若弹出「向右滑动验证」滑块，用已验证的拟人轨迹自动拖过（无需手动）；
6. 登录成功进入「精灵家」；
7. 从 App 运行时内存里抓 authInfo，导出到 %TEMP%\tg_app\authinfo.json 并复制到剪贴板。

用法：
    powershell -ExecutionPolicy Bypass -File tools\login_helper.ps1
    powershell -ExecutionPolicy Bypass -File tools\login_helper.ps1 -Mobile 13800138000 -Code 123456
    powershell -ExecutionPolicy Bypass -File tools\login_helper.ps1 -Force      # 已登录也重新登录

拿到 authInfo 后，在 Home Assistant「添加集成 → 天猫精灵 → 粘贴设备令牌（authInfo）」里 Ctrl+V 即可。
#>
[CmdletBinding()]
param(
    [string]$Mobile = "13800138000",
    [string]$Code = "",
    [string]$Password = "",
    [switch]$Force,
    [string]$Adb = "C:\leidian\LDPlayer14\adb.exe",
    [string]$LdPlayer = "C:\leidian\LDPlayer14\dnplayer.exe",
    [string]$Serial = "",
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path (Join-Path $root "custom_components\tmall_genie"))) {
    $root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
}
$emu = Join-Path $root "tools\emulator"

function Find-Python {
    $cands = @()
    if ($Python) { $cands += $Python }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { $cands += $cmd.Source }
    $cands += "C:\Users\hunl1\AppData\Local\Doubao\User Data\sandbox_runtime\bases\443d029cf52a32ab98529bf54f395ce1\python\python.exe"
    foreach ($base in @("$env:LOCALAPPDATA\Programs\Python", "$env:ProgramFiles\Python3", "C:\Python3")) {
        if (Test-Path $base) {
            $cands += (Get-ChildItem $base -Recurse -Filter python.exe -ErrorAction SilentlyContinue |
                Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName)
        }
    }
    foreach ($c in $cands) {
        if ($c -and (Test-Path $c)) {
            try { & $c -c "import sys" 2>$null; if ($LASTEXITCODE -eq 0) { return $c } } catch { }
        }
    }
    return $null
}

$python = Find-Python
if (-not $python) { throw "找不到可用的 python。请用 -Python 指定，例如 -Python C:\Python312\python.exe" }
Write-Host "==> 使用 python：$python" -ForegroundColor Cyan

function Say($text) { Write-Host "==> $text" -ForegroundColor Cyan }
function Warn($text) { Write-Host "!!  $text" -ForegroundColor Yellow }

function Ensure-Emulator {
    if (-not (Get-Process dnplayer -ErrorAction SilentlyContinue)) {
        Say "启动雷电模拟器…"
        Start-Process -FilePath $LdPlayer -WindowStyle Minimized
        for ($i = 0; $i -lt 60; $i++) {
            Start-Sleep -Seconds 3
            if (Get-Process dnplayer -ErrorAction SilentlyContinue) { break }
        }
    }
    Say "等待 adb 连上 $Serial …"
    & $Adb connect $Serial 2>&1 | Out-Null
    for ($i = 0; $i -lt 40; $i++) {
        $out = & $Adb -s $Serial shell "getprop sys.boot_completed" 2>&1
        if ($out -match "1") { Say "模拟器已就绪"; return }
        Start-Sleep -Seconds 3
    }
    Warn "模拟器启动超时，后面可能失败"
}

function Get-Pid([string]$pkg) {
    $out = & $Adb -s $Serial shell "pidof $pkg" 2>&1
    return ($out -split "\s+" | Where-Object { $_ }) | Select-Object -First 1
}

function Start-App {
    Say "打开天猫精灵 App"
    & $Adb -s $Serial shell "am start -n com.alibaba.ailabs.tg/.splash.WelcomeActivity" 2>&1 | Out-Null
    Start-Sleep -Seconds 12
}

function Ui([string[]]$args_) {
    & $python (Join-Path $emu "android_ui.py") @args_
}

function Grab-AuthInfo {
    Say "从 App 内存抓 authInfo"
    & $python (Join-Path $emu "grab_authinfo.py") --adb $Adb --serial $Serial
    return ($LASTEXITCODE -eq 0)
}

function Resolve-Serial {
    if ($Serial) {
        & $Adb connect $Serial 2>&1 | Out-Null
        return $Serial
    }
    $lines = & $Adb devices 2>&1
    $ready = $lines | Where-Object { $_ -match "\tdevice\s*$" } | ForEach-Object { ($_ -split "`t")[0] }
    if (-not $ready) {
        & $Adb connect 127.0.0.1:5555 2>&1 | Out-Null
        Start-Sleep -Seconds 2
        $lines = & $Adb devices 2>&1
        $ready = $lines | Where-Object { $_ -match "\tdevice\s*$" } | ForEach-Object { ($_ -split "`t")[0] }
    }
    if ($ready) { return ($ready | Select-Object -First 1) }
    return "127.0.0.1:5555"
}

$Serial = Resolve-Serial
Ensure-Emulator
Say "使用设备：$Serial"

if (-not (Get-Pid "com.alibaba.ailabs.tg")) { Start-App }

if (-not $Force) {
    Say "先试一次：若已登录，直接取凭证"
    if (Grab-AuthInfo) {
        Say "完成：authInfo 已导出并复制到剪贴板"
        exit 0
    }
    Warn "没取到凭证，说明 App 还没登录，开始走登录流程"
}

# ---------------------------------------------------------------- 登录流程
Start-App
Say "填写手机号 $Mobile 并下发验证码"
& $python (Join-Path $emu "sms_login_step1.py") $Mobile
if ($LASTEXITCODE -ne 0) { Warn "下发验证码这一步没走通，请手工在模拟器里点一下「获取验证码」" }

if (-not $Code) {
    $Code = Read-Host "请输入手机收到的短信验证码"
}
if (-not $Code) { throw "没有验证码，无法继续" }

Say "填入验证码并提交"
Ui @("text", $Code) 2>&1 | Out-Null
Start-Sleep -Milliseconds 800
foreach ($btn in @("登录", "确定", "下一步")) {
    $dump = Ui @("dump") 2>$null | Out-String
    if ($dump -match $btn) { Ui @("click", $btn) | Out-Null; break }
}
if ($Password) {
    Say "若停在密码登录页，自动填密码"
    $dump = Ui @("dump") 2>$null | Out-String
    if ($dump -match "密码") {
        Ui @("text", $Password) | Out-Null
        Start-Sleep -Milliseconds 500
        if (($dump = Ui @("dump") 2>$null | Out-String) -match "登录") { Ui @("click", "登录") | Out-Null }
    }
}

# ---------------------------------------------------------------- 滑块
Start-Sleep -Seconds 3
Say "检查是否弹出滑块验证"
$hit = Ui @("wait", "向右滑动", 15) 2>$null | Out-String
if ($hit -match "向右滑动" -or $hit -match "拖动下方滑块") {
    Say "检测到滑块，用拟人轨迹自动拖过"
    & $python (Join-Path $emu "slide_punish.py") --reset --arc 12 --duration 1.05
    Start-Sleep -Seconds 3
} else {
    Say "没有滑块，继续"
}

# ---------------------------------------------------------------- 等首页
Say "等待进入「精灵家」首页"
$ok = $false
for ($i = 0; $i -lt 12; $i++) {
    $dump = Ui @("dump") 2>$null | Out-String
    if ($dump -match "全部设备" -or $dump -match "精灵家" -or $dump -match "我的") { $ok = $true; break }
    Start-Sleep -Seconds 5
}
if (-not $ok) { Warn "没确认到首页，仍尝试抓取凭证" }

if (Grab-AuthInfo) {
    Say "完成：authInfo 已导出并复制到剪贴板，去 Home Assistant 粘贴即可"
    exit 0
}
Warn "抓取失败：请在模拟器里确认已进入「精灵家」，再重跑本脚本（不带 -Force）"
exit 1
