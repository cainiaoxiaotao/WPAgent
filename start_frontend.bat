@echo off
setlocal

cd /d "%~dp0"

if not exist "frontend\package.json" (
    echo [WPAgent] frontend\package.json not found.
    exit /b 1
)

pushd frontend
if not exist "node_modules" (
    echo [WPAgent] Frontend dependencies not found. Running npm install...
    call npm install
    if errorlevel 1 (
        popd
        exit /b 1
    )
)

echo [WPAgent] Starting frontend at http://127.0.0.1:5173
call npm run dev -- --host 127.0.0.1
popd

