@echo off
title AIVA PC-A Node Agent
echo ========================================================
echo   AIVA PC-A Node Agent Launcher (psking004)
echo ========================================================
echo Target Gateway: http://10.192.171.59:5051
echo Listening Port: 5052
echo Workspace:      C:\AIVA_Workspace
echo ========================================================

:: Ensure workspace exists
if not exist "C:\AIVA_Workspace" (
    mkdir "C:\AIVA_Workspace"
)

:: Prompt for cluster token if not set
if "%AIVA_CLUSTER_TOKEN%"=="" (
    set /p AIVA_CLUSTER_TOKEN="Enter Cluster Token [default: aiva-cluster-secure-token-2026]: "
)
if "%AIVA_CLUSTER_TOKEN%"=="" (
    set AIVA_CLUSTER_TOKEN=aiva-cluster-secure-token-2026
)

echo Starting agent...
python "%~dp0standalone_pc_a_agent.py" --port 5052 --gateway http://10.192.171.59:5051 --token %AIVA_CLUSTER_TOKEN% --workspace C:\AIVA_Workspace
pause
