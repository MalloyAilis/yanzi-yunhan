@echo off
rem One-time environment setup for a new PC (source mode).
rem Creates .venv and installs Python deps. No browser download needed:
rem the app uses the system-installed Google Chrome or Microsoft Edge.
rem
rem Note: try official PyPI first, fall back to Tsinghua mirror. Some package
rem resolutions fail on mirrors under very new Python (3.14) — official PyPI
rem is the most reliable source.
chcp 65001 >nul
cd /d "%~dp0"
cd ..                     rem 回到项目根目录（本脚本位于 _dev/ 子目录）

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] 未在 PATH 找到 python，请先安装 Python 3.10+。
    echo         推荐 Anaconda 或 python.org 安装包（需勾选 Add to PATH）。
    pause
    exit /b 1
)

if exist ".venv\Scripts\python.exe" (
    echo [OK] .venv 已存在，将升级依赖...
) else (
    echo [SETUP] 创建虚拟环境 .venv ...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] 创建 .venv 失败
        pause
        exit /b 1
    )
)

echo [SETUP] 安装依赖（官方 PyPI，失败自动回退清华镜像）...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 (
    echo [WARN] pip 升级失败，继续...
)

".venv\Scripts\python.exe" -m pip install -r "_dev\requirements.txt"
if errorlevel 1 (
    echo [WARN] 官方 PyPI 安装失败，改用清华镜像重试...
    ".venv\Scripts\python.exe" -m pip install -r "_dev\requirements.txt" -i https://pypi.tuna.tsinghua.edu.cn/simple
    if errorlevel 1 (
        echo [ERROR] 依赖安装失败。请检查网络，或手动执行:
        echo         .venv\Scripts\python.exe -m pip install -r _dev\requirements.txt
        pause
        exit /b 1
    )
)

echo.
echo [DONE] 环境就绪。双击「启动.vbs」运行程序。
echo        浏览器自动调用系统 Chrome/Edge（无需下载）。
pause
