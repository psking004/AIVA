@echo off
title Stop AIVA PC-A Node Agent
echo Stopping any running AIVA Node Agent processes on port 5052...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":5052" ^| findstr "LISTENING"') do (
    echo Terminating PID %%a...
    taskkill /F /PID %%a
)
echo Done.
pause
