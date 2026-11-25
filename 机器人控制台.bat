@echo off
chcp 65001 >nul
rem 机器人控制台 · 快捷入口（Windows）
rem 逻辑全在 ..\连接\共享\控制台入口.py（两个控制台共用的那一份）。
setlocal
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo 找不到 Python ^(需要 3.8+^)：装一个 python.org 的包，装的时候勾上 Add python.exe to PATH
  pause
  exit /b 127
)
%PY% "%~dp0..\连接\共享\控制台入口.py" 机器人 %*
if errorlevel 1 pause
