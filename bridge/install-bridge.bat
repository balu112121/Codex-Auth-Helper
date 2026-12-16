@echo off
setlocal
chcp 65001 >nul
set "BRIDGE_DIR=%~dp0"
set "BRIDGE_EXE=%BRIDGE_DIR%codex-cloud-appserver.exe"

if not exist "%BRIDGE_EXE%" (
  echo [错误] 未找到 codex-cloud-appserver.exe，请把本脚本放在桥接器目录中运行。
  pause
  exit /b 1
)

where python >nul 2>nul
if errorlevel 1 (
  echo [错误] 未找到 python，请先安装 Python 3.10+ 并勾选 Add python.exe to PATH。
  pause
  exit /b 1
)

echo [1/2] 安装 Python 依赖 websocket-client ...
python -m pip install --user websocket-client
if errorlevel 1 (
  echo [警告] 依赖安装失败，请手动执行: python -m pip install websocket-client
)

echo [2/2] 设置环境变量 CODEX_CLI_PATH ...
setx CODEX_CLI_PATH "%BRIDGE_EXE%" >nul
if errorlevel 1 (
  echo [错误] 设置环境变量失败。
  pause
  exit /b 1
)

echo.
echo 安装完成！
echo CODEX_CLI_PATH = %BRIDGE_EXE%
echo 请完全退出并重新启动 ChatGPT 桌面应用。
pause
