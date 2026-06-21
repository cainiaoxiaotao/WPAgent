@echo off
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
cd /d D:\workspace_2026\20260518_WPAgent\code\V3\frontend\src-tauri
cargo build --release
pause
