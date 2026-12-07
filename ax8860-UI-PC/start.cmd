@echo off
cd /d "%~dp0"
where uv >nul 2>nul
if errorlevel 1 (
    echo uv was not found. Install uv or add it to PATH.
    pause
    exit /b 1
)
uv run python main.py %*
if errorlevel 1 pause
