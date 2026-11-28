@echo off
chcp 65001 >nul
rem 停止机器人本体 / 控制台（persona-machine）· Windows
rem Windows 没 systemd：按命令行特征找进程再 taskkill（不误杀别的 python）。
rem   停止.bat            停 本体 + 控制台
rem   停止.bat 本体        只停机器人本体
rem   停止.bat 控制台      只停控制台
rem 起：启动.bat
setlocal enabledelayedexpansion
cd /d "%~dp0"

if "%~1"=="" (
  call :stop_one "本体" "启动入口.py"
  call :stop_one "控制台" "控制台\服务.py"
) else if /i "%~1"=="本体" (
  call :stop_one "本体" "启动入口.py"
) else if /i "%~1"=="控制台" (
  call :stop_one "控制台" "控制台\服务.py"
) else (
  echo 不认识的对象：%~1 ^(用 本体 / 控制台^)
  pause
  exit /b 2
)
exit /b 0

:stop_one
rem %1=显示名 %2=命令行特征
set "PAT=%~2"
set "NAM=%~1"
set "FOUND=0"
for /f "skip=1" %%P in ('wmic process where "CommandLine like '%%!PAT%%'" get ProcessId 2^>nul') do (
  if not "%%P"=="" (
    set "FOUND=1"
    echo 停止 !NAM! ^(pid %%P^)…
    taskkill /f /pid %%P >nul 2>nul
  )
)
if "!FOUND!"=="1" (
  echo ✅ !NAM! 已停止
) else (
  echo ^(!NAM! 本来就没在跑^)
)
exit /b 0
