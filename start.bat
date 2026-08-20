@echo off
title CommandDB Service
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] 未找到虚拟环境，请先运行:
    echo   python -m venv .venv
    echo   .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)
echo 正在启动 CommandDB 服务...
echo Web 管理页: http://127.0.0.1:8765
.venv\Scripts\python.exe run.py
pause
