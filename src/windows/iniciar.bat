@echo off
cd /d "%~dp0"
.venv\Scripts\python -s app\run.py start || pause
