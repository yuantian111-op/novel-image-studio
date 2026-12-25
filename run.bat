@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo   墨影 · 小说转画面
echo   正在启动本地服务 http://127.0.0.1:8760
echo   关闭这个窗口即可停止
echo.
start "" http://127.0.0.1:8760
python server.py --port 8760
pause
