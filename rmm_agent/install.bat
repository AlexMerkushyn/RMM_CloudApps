@echo off
setlocal

:: Request Admin Privileges
net session >nul 2>&1
if %errorLevel% NEQ 0 (
    echo Requesting Administrator privileges...
    powershell -Command "Start-Process '%~dpnx0' -Verb RunAs"
    exit /b
)

echo ==========================================
echo    RMM Agent Installer
echo ==========================================

:: Variables
set "INSTALL_DIR=C:\Program Files\RMM_Agent"
set "SERVICE_NAME=RMMAgentService"
set "BIN_NAME=rmm_agent.exe"

set /p SERVER_URL="Enter RMM Server URL (e.g., https://rmm.example.com): "
set /p INSTALL_TOKEN="Enter Installation Token: "

if "%SERVER_URL%"=="" (
    echo Error: Server URL is required.
    pause
    exit /b 1
)

if "%INSTALL_TOKEN%"=="" (
    echo Error: Installation Token is required.
    pause
    exit /b 1
)

:: Create directories
echo Creating installation directory at %INSTALL_DIR%...
mkdir "%INSTALL_DIR%" 2>nul
mkdir "%INSTALL_DIR%\app_A" 2>nul
mkdir "%INSTALL_DIR%\app_B" 2>nul
mkdir "%INSTALL_DIR%\certs" 2>nul

echo Active partition tracking...
echo app_A > "%INSTALL_DIR%\active_partition.txt"

:: Normally here you would download the latest dist.zip from the server
:: For this script, we assume the binaries are next to the bat file
echo Copying binaries...
xcopy /y /e /i "dist\rmm_agent\*" "%INSTALL_DIR%\app_A\"
xcopy /y /e /i "dist\watchdog\*" "%INSTALL_DIR%\app_A\"

:: Stop service if exists
sc stop %SERVICE_NAME% >nul 2>&1
sc delete %SERVICE_NAME% >nul 2>&1

:: Register service using NSSM or basic sc
:: Since NSSM is third party, we register using native sc.
:: NOTE: Python scripts/pyinstaller EXEs don't natively respond to Windows Service Control Manager (SCM).
:: In a robust production environment, you should wrap it with Win32Service or NSSM.
:: Here we use NSSM hypothetically or native powershell job scheduler

echo Registering service...
:: Fallback to Scheduled Task acting as a service if NSSM is not provided
schtasks /create /f /tn "%SERVICE_NAME%" /ru "SYSTEM" /tr "'%INSTALL_DIR%\app_A\%BIN_NAME%' --server '%SERVER_URL%' --token '%INSTALL_TOKEN%'" /sc onstart

echo Starting service...
schtasks /run /tn "%SERVICE_NAME%"

echo.
echo ==========================================
echo RMM Agent Installed successfully!
echo It will now run in the background.
echo ==========================================
pause
