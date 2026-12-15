@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Starting A-share Live Signal Dashboard Server on port 8765...
start "A-Share Live Server" /min cmd /c "python -u "%~dp0live_server.py" --port 8765"
timeout /t 4 /nobreak >nul
start "" "http://127.0.0.1:8765/backtest_report.html"
echo Dashboard opened in browser: http://127.0.0.1:8765/backtest_report.html
