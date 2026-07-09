@echo off
cd /d "%~dp0"
call .venv\Scripts\activate.bat
echo Testing Gemini TTS (Aoede voice)...
python scripts\test_tts.py
echo.
pause
