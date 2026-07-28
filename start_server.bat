@echo off
setlocal

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [WPAgent] Python virtual environment not found. Run install.bat first.
    exit /b 1
)

if not exist "config\user_config.yaml" (
    echo [WPAgent] config\user_config.yaml not found.
    echo [WPAgent] Copy config\user_config.yaml.example to config\user_config.yaml and edit it first.
    exit /b 1
)

call ".venv\Scripts\activate.bat"
python -m agent.server --host 127.0.0.1 --port 8000

