@echo off
cd /d "%~dp0.."
call .venv\Scripts\activate.bat
python scripts\test_voice_pipeline.py
pause
