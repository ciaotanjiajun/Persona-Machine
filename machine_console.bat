@echo off
chcp 65001 >nul
rem Machine console top-level shim; real launcher in source/runtime/launcher.bat
call "%~dp0source\runtime\launcher.bat" %*
exit /b %errorlevel%
