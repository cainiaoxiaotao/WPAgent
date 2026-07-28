@echo off
setlocal

cd /d "%~dp0"

echo [WPAgent] Creating Python virtual environment...
if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv
    if errorlevel 1 (
        echo [WPAgent] Failed to create Python virtual environment.
        exit /b 1
    )
)

echo [WPAgent] Installing Python dependencies...
call ".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 exit /b 1
call ".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 exit /b 1

if not exist "config\user_config.yaml" (
    echo [WPAgent] Creating config\user_config.yaml from template...
    copy "config\user_config.yaml.example" "config\user_config.yaml" >nul
)

if exist "frontend\package.json" (
    echo [WPAgent] Installing frontend dependencies...
    pushd frontend
    call npm install
    if errorlevel 1 (
        popd
        echo [WPAgent] Frontend dependency installation failed.
        exit /b 1
    )
    popd
)

echo.
echo [WPAgent] Installation finished.
echo [WPAgent] Edit config\user_config.yaml before running real simulations.
echo.
echo [WPAgent] CLI:      start_cli.bat
echo [WPAgent] Backend:  start_server.bat
echo [WPAgent] Frontend: start_frontend.bat

