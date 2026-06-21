@echo off
echo Cleaning up Electron leftovers...
rmdir /s /q node_modules\electron
echo Done. Running npm install...
call npm install --legacy-peer-deps
echo All done!
pause
