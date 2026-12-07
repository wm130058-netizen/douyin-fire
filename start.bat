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
        echo Failed to install dependencies.
        pause
        exit /b 1
    )
)

if not exist "config.yaml" (
    if exist "config.example.yaml" (
        copy /Y "config.example.yaml" "config.yaml" >nul
    )
)

powershell -NoProfile -Command "try { $c = New-Object Net.Sockets.TcpClient('127.0.0.1', 8765); $c.Close(); exit 0 } catch { exit 1 }" >nul 2>&1
if errorlevel 1 (
    if exist ".venv\Scripts\pythonw.exe" (
        start "" /B ".venv\Scripts\pythonw.exe" main.py
    ) else (
        start "" /B ".venv\Scripts\python.exe" main.py
    )
    timeout /t 2 /nobreak >nul
)

start "" "http://127.0.0.1:8765"
exit /b 0