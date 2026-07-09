@echo off
cd /d "%~dp0"
call .venv\Scripts\activate.bat
start "AI GF Backend" cmd /k python run_backend.py
timeout /t 3 /nobreak >nul
python desktop\main.py
