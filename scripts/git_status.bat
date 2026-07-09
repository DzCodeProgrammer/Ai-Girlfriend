@echo off
cd /d "%~dp0"
git status
echo ---
git remote -v
echo ---
git log -3 --oneline 2>nul
