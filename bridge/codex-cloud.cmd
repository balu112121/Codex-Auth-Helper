@echo off
setlocal
python "%~dp0codex-cloud.py" %*
exit /b %errorlevel%
