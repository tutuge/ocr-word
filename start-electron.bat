@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Starting ocr-word (Electron)...
call npm run electron:start
if errorlevel 1 pause
