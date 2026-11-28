@echo off
chcp 65001 >nul
rem 启动机器人本体 / 控制台（persona-machine）· Windows
rem 跟 Linux 的 启动.sh 对应 —— Windows 没 systemd，直接起 python 后台进程。
rem   启动.bat            起 本体(:8080) + 控制台(:8100)
rem   启动.bat status     看现在跑没跑
rem   启动.bat 本体        只起机器人本体
rem   启动.bat 控制台      只起控制台
rem 停：停止.bat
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

if /i "%~1"=="status" goto :status

if "%~1"=="" (
  call :start_one "本体" "启动入口.py --人格 伊蕾娜" "%~dp0启动入口.py" "%~dp0"
  call :start_one "控制台" "控制台\服务.py --不开浏览器" "%~dp0控制台\服务.py" "%~dp0控制台"
) else if /i "%~1"=="本体" (
  call :start_one "本体" "启动入口.py --人格 伊蕾娜" "%~dp0启动入口.py" "%~dp0"
) else if /i "%~1"=="控制台" (
  call :start_one "控制台" "控制台\服务.py --不开浏览器" "%~dp0控制台\服务.py" "%~dp0控制台"
) else (
  echo 不认识的对象：%~1 ^(用 本体 / 控制台^)
  pause
  exit /b 2
)
exit /b 0

:start_one
rem %1=显示名 %2=命令行特征(查杀用) %3=脚本绝对路径 %4=工作目录
echo 启动 %~1 …
start "persona-machine-%~1" /min /d "%~4" %PY% "%~3" %~2
echo ✅ %~1 已启动（后台窗口 persona-machine-%~1）
exit /b 0

:status
echo ===== 机器人 本体 / 控制台 状态 =====
for %%S in ("启动入口.py --人格 伊蕾娜:本体" "控制台\服务.py:控制台") do (
  for /f "tokens=1,2 delims=:" %%A in (%%S) do (
    set "PAT=%%~A"
    set "NAM=%%~B"
    setlocal enabledelayedexpansion
    set "FOUND="
    for /f "skip=1" %%P in ('wmic process where "CommandLine like '%%!PAT%%'" get ProcessId 2^>nul') do set "FOUND=%%P"
    if defined FOUND (
      echo   !NAM!  运行中^(pid !FOUND!^)
    ) else (
      echo   !NAM!  没在跑
    )
    endlocal
  )
)
exit /b 0
