@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Creating Python virtual environment .venv ...
    python -m venv .venv
    if errorlevel 1 (
        echo Failed to create .venv. Please ensure Python 3.10+ is installed.
        pause
        exit /b 1
    )
)

call ".venv\Scripts\activate.bat"

python -c "import fastapi, playwright, apscheduler, openai, winotify, yaml" >nul 2>&1
if errorlevel 1 (
    echo [2/4] Installing dependencies...
    pip install -r requirements.txt
    if errorlevel 1 (
        echo Failed to install dependencies. Please check network or pip config.
        pause
        exit /b 1
    )
)

if not exist "config.yaml" (
    if exist "config.example.yaml" (
        copy /Y "config.example.yaml" "config.yaml" >nul
    )
)

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" launcher.py
) else (
    start "" ".venv\Scripts\python.exe" launcher.py
)
exit /b 0