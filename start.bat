@echo off
chcp 65001 >nul 2>&1
title 拾光集 · 他山石下载器

echo.
echo   拾光集 · 他山石下载器
echo   正在启动...
echo.

cd /d "%~dp0src"

REM Try to find Python: prefer workbuddy python, then system python
set "PYTHON="

if exist "C:\Users\%USERNAME%\.workbuddy\binaries\python\versions\3.13.12\python.exe" (
    set "PYTHON=C:\Users\%USERNAME%\.workbuddy\binaries\python\versions\3.13.12\python.exe"
    goto :found
)

where python >nul 2>&1
if %errorlevel%==0 (
    set "PYTHON=python"
    goto :found
)

where python3 >nul 2>&1
if %errorlevel%==0 (
    set "PYTHON=python3"
    goto :found
)

echo [错误] 未找到 Python，请安装 Python 3.10+
echo 下载地址: https://www.python.org/downloads/
pause
exit /b 1

:found
echo   Python: %PYTHON%

REM Install dependencies if needed
"%PYTHON%" -c "import fastapi" >nul 2>&1
if %errorlevel% neq 0 (
    echo   正在安装依赖...
    "%PYTHON%" -m pip install -r "%~dp0requirements.txt" --quiet
)

echo   启动服务器 (端口 8080)...
echo   地址: http://localhost:8080
echo   按 Ctrl+C 停止
echo.

"%PYTHON%" main.py

pause
