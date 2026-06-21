@echo off
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
cd /d D:\workspace_2026\20260518_WPAgent\code\V3\frontend
npx tauri init --app-name "WPAgent" --window-title "WPAgent" --frontend-dist "../dist" --dev-url "http://localhost:5173" --before-dev-command "npm run dev" --before-build-command "npm run build" --ci
