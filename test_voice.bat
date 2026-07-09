@echo off
cd /d "%~dp0"
call .venv\Scripts\activate.bat
echo.
echo === Voice Pipeline Test ===
echo 1. Bicara saat diminta
echo 2. Diam 1 detik setelah selesai bicara
echo.
python scripts\test_voice_pipeline.py
pause
