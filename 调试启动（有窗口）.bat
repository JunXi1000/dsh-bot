@echo off
chcp 65001 >nul 2>&1
setlocal
cd /d "%~dp0"
title QQ Bot 控制台 - 调试模式

echo.
echo   ================================================
echo        QQ Bot 控制台  ·  调试模式（保留日志窗口）
echo   ================================================
echo.
echo   日常使用请双击桌面的「QQ Bot 控制台」快捷方式，
echo   那个不会弹命令窗口。本文件只在排查问题时用。
echo.

if not exist "%~dp0panel\assets\bot.ico" (
  where python >nul 2>&1 && python "%~dp0panel\make_icon.py" >nul 2>&1
)

set "PYEXE="
where py >nul 2>&1 && set "PYEXE=py -3"
if not defined PYEXE (
  where python >nul 2>&1 && set "PYEXE=python"
)
if not defined PYEXE (
  echo   [错误] 未找到 Python，请先安装 Python 3.9 及以上版本，安装时勾选 Add to PATH
  echo.
  pause
  exit /b 1
)

%PYEXE% "%~dp0panel\panel.py"
set "RC=%ERRORLEVEL%"

if not "%RC%"=="0" (
  echo.
  echo   面板异常退出，代码 %RC%
  pause
)
exit /b %RC%
