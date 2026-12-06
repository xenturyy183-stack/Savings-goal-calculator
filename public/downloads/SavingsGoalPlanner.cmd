@echo off
setlocal

set "APP_URL=https://savings-goal-calculator-mu.vercel.app/login"
set "EDGE_PATH="

if defined ProgramW6432 if exist "%ProgramW6432%\Microsoft\Edge\Application\msedge.exe" set "EDGE_PATH=%ProgramW6432%\Microsoft\Edge\Application\msedge.exe"
if not defined EDGE_PATH if defined ProgramFiles(x86) if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" set "EDGE_PATH=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if not defined EDGE_PATH if defined LOCALAPPDATA if exist "%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe" set "EDGE_PATH=%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"
if not defined EDGE_PATH (
    for /f "tokens=2,*" %%A in ('reg query "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe" /ve 2^>nul ^| findstr /i "REG_SZ"') do set "EDGE_PATH=%%B"
)

if not defined EDGE_PATH (
    echo Microsoft Edge was not found. Install or repair Edge, then try again.
    pause
    exit /b 1
)

if not defined LOCALAPPDATA set "LOCALAPPDATA=%USERPROFILE%\AppData\Local"
set "EDGE_PROFILE=%LOCALAPPDATA%\SavingsGoalPlanner\EdgeProfile"

start "" "%EDGE_PATH%" --no-first-run --user-data-dir="%EDGE_PROFILE%" --app="%APP_URL%"
