# 创建 / 修复桌面快捷方式：直接指向 pythonw.exe（不经过 bat，因此不会弹命令窗口）
#
# 注意：桌面位于 OneDrive 同步目录时，刚生成/正在上传的 .lnk 会被同步引擎占住，
# 直接 $lnk.Save() 写到桌面会随机报 UnauthorizedAccessException。
# 因此统一改为「先在临时目录生成 → 再带重试覆盖到桌面」。

$ErrorActionPreference = 'Continue'

$panelDir   = $PSScriptRoot
$scriptPath = Join-Path $panelDir 'panel.py'
$iconPath   = Join-Path $panelDir 'assets\bot.ico'
$desktop    = [Environment]::GetFolderPath('Desktop')
$lnkPath    = Join-Path $desktop 'QQ Bot 控制台.lnk'

function Find-GuiPython {
    # 1) Python Launcher 的 pyw.exe：跨版本升级不会失效
    $cands = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Launcher\pyw.exe'),
        (Join-Path $env:WINDIR 'pyw.exe')
    )
    foreach ($c in $cands) { if (Test-Path -LiteralPath $c) { return $c } }

    # 2) 常见安装位置的 pythonw.exe（优先用户自装版本，避开各类内嵌运行时）
    $patterns = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python*\pythonw.exe'),
        'C:\Python*\pythonw.exe',
        'D:\Python*\pythonw.exe'
    )
    foreach ($p in $patterns) {
        $hit = Get-ChildItem -Path $p -ErrorAction SilentlyContinue |
               Sort-Object FullName -Descending | Select-Object -First 1
        if ($hit) { return $hit.FullName }
    }

    # 3) PATH
    $cmd = Get-Command pythonw.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

function Fail($msg) {
    Write-Host ''
    Write-Host "  [失败] $msg" -ForegroundColor Red
    Write-Host ''
    exit 1
}

$exe = Find-GuiPython
if (-not $exe) {
    Fail '没找到 pythonw.exe。请安装 Python 3.9+ 并勾选 Add Python to PATH，再重新运行。'
}

if (-not (Test-Path -LiteralPath $iconPath)) {
    $py = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($py) { & $py.Source (Join-Path $panelDir 'make_icon.py') | Out-Null }
}

# ---------- 1. 在临时目录生成快捷方式（不碰 OneDrive） ----------
$tmpLnk = Join-Path $env:TEMP ('qqbot_' + [guid]::NewGuid().ToString('N') + '.lnk')
try {
    $shell = New-Object -ComObject WScript.Shell
    $tmp = $shell.CreateShortcut($tmpLnk)
    $tmp.TargetPath       = $exe
    $tmp.Arguments        = '"' + $scriptPath + '"'
    $tmp.WorkingDirectory = $panelDir
    if (Test-Path -LiteralPath $iconPath) { $tmp.IconLocation = $iconPath + ',0' }
    $tmp.Description      = '启动 SSH 隧道与 QQ Bot 管理面板（无窗口）'
    $tmp.WindowStyle      = 1
    $tmp.Save()
} catch {
    Fail ("生成临时快捷方式失败：" + $_.Exception.Message)
}

# ---------- 2. 带重试地覆盖到桌面 ----------
$ok = $false
$lastErr = ''
for ($i = 1; $i -le 5; $i++) {
    try {
        Copy-Item -LiteralPath $tmpLnk -Destination $lnkPath -Force -ErrorAction Stop
        $ok = $true
        break
    } catch {
        $lastErr = $_.Exception.Message
        # 目标被占用（OneDrive 同步 / 杀软扫描）：删掉旧文件再试
        try {
            if (Test-Path -LiteralPath $lnkPath) {
                Remove-Item -LiteralPath $lnkPath -Force -Confirm:$false -ErrorAction Stop
            }
        } catch { }
        Start-Sleep -Milliseconds (500 * $i)
    }
}
Remove-Item -LiteralPath $tmpLnk -Force -ErrorAction SilentlyContinue

if (-not $ok) {
    Fail ("无法写入桌面快捷方式。`n         路径：$lnkPath`n         原因：$lastErr`n         常见于 OneDrive 正在同步该文件，或被安全软件锁住；`n         稍等几秒重试，或暂停 OneDrive 同步后再运行本脚本。")
}

Write-Host ''
Write-Host '  已创建快捷方式：' -ForegroundColor Green
Write-Host "    $lnkPath"
Write-Host "    运行程序：$exe"
Write-Host '  双击即可启动，不会弹出命令窗口。'
Write-Host ''
