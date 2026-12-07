@echo off
chcp 65001 >nul 2>&1
setlocal
cd /d "%~dp0"

echo.
echo   ================================================
echo        QQ Bot 控制台  ·  创建 / 修复快捷方式
echo   ================================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0panel\mk-shortcut.ps1"
if errorlevel 1 (
  echo.
  pause
  exit /b 1
)

echo   按任意键关闭本窗口…
pause >nul
exit /b 0
