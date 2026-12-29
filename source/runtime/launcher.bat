@echo off
chcp 65001 >nul
setlocal
rem Machine console launcher (Windows, in source/runtime/). Thin shell: find python, hand args to console_entry.
pushd "%~dp0..\.." >nul
set "HERE=%CD%"
popd >nul

set "PY="
if defined PYTHON set "PY=%PYTHON%"
if not defined PY (
  where py >nul 2>&1 && set "PY=py -3"
)
if not defined PY (
  where python >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo Python 3 not found. Install Python 3 and requirements.txt, or set PYTHON=... >&2
  exit /b 127
)

if exist "%HERE%..\run_bridge.py" (
  %PY% "%HERE%..\run_bridge.py" open-machine %*
) else (
  %PY% "%HERE%..\Bridge\source\console\scripts\console_entry.py" 机器人 %*
)
endlocal
