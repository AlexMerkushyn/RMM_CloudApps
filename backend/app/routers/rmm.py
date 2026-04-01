import os
import shutil
import tempfile
import zipfile
import json
from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks, Request
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
import uuid
import datetime
from typing import Optional
from pydantic import BaseModel

from app.db.session import get_db
from app.models.user import User
from app.models.company import Company
from app.models.rmm import RMMDevice
from app.dependencies import get_current_user
from app.utils.rmm_tokens import create_rmm_installation_token, verify_rmm_installation_token
from app.utils.mtls_ca import sign_agent_csr, load_ca
from cryptography.hazmat.primitives import serialization

router = APIRouter()

class TokenResponse(BaseModel):
    install_token: str
    expires_in_hours: int = 24
    company_id: str

class RegisterRequest(BaseModel):
    token: str
    csr_pem: str
    hostname: str
    mac_address: str
    os_info: Optional[str] = None
    ip_address: Optional[str] = None

class RegisterResponse(BaseModel):
    device_id: str
    client_cert_pem: str
    ca_cert_pem: str

@router.post("/install-token/{company_id}", response_model=TokenResponse)
async def generate_install_token(
    company_id: str, 
    current_user: User = Depends(get_current_user), 
    db: AsyncSession = Depends(get_db)
):
    """Generates a short-lived installation JWT token for deploying agents to a specific company."""
    result = await db.execute(select(Company).where(Company.id == company_id))
    company = result.scalar_one_or_none()
    
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
        
    token = create_rmm_installation_token(company_id=str(company.id), company_name=company.name)
    return {"install_token": token, "expires_in_hours": 24, "company_id": str(company.id)}

@router.post("/register", response_model=RegisterResponse)
async def register_agent(
    request: RegisterRequest, 
    db: AsyncSession = Depends(get_db)
):
    """
    RMM Agent Registration Endpoint.
    1. Verifies the installation token.
    2. Generates a new Device ID.
    3. Signs the agent's CSR with the Internal CA (mTLS).
    4. Registers the device in the database.
    5. Returns the signed cert, device ID, and CA root cert.
    """
    try:
        payload = verify_rmm_installation_token(request.token)
        company_id = payload.get("company_id")
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))
        
    device_id = str(uuid.uuid4())
    
    try:
        client_cert = sign_agent_csr(request.csr_pem, device_id)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to sign CSR: {e}")
        
    # Load CA cert
    _, ca_cert = load_ca()
    ca_cert_pem = ca_cert.public_bytes(serialization.Encoding.PEM).decode("utf-8")
    
    new_device = RMMDevice(
        id=device_id,
        company_id=company_id,
        hostname=request.hostname,
        mac_address=request.mac_address,
        os_info=request.os_info,
        ip_address=request.ip_address,
        status="registered",
        last_seen=datetime.datetime.utcnow()
    )
    
    db.add(new_device)
    await db.commit()
    await db.refresh(new_device)
    
    return {
        "device_id": device_id,
        "client_cert_pem": client_cert,
        "ca_cert_pem": ca_cert_pem
    }

@router.get("/company/{company_id}/devices")
async def get_company_devices(
    company_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Returns a list of registered RMM devices for a specific company."""
    result = await db.execute(select(RMMDevice).where(RMMDevice.company_id == company_id))
    devices = result.scalars().all()
    return devices

@router.post("/device/{device_id}/trigger-update")
async def trigger_agent_update(device_id: str):
    """
    Sends a signal to the agent to perform an OTA update.
    The agent will download the latest binary from the server and swap partitions.
    """
    from .rmm_ws import manager
    
    # In a real scenario, this URL would point to a specific version or latest.zip
    # For now, we point to the master template ZIP on the server
    update_url = "http://getupway.com/static/rmm_template/rmm_agent.zip"
    
    await manager.send_to_agent(device_id, {
        "type": "ota_update",
        "url": update_url,
        "signature": "dev_mode_bypass"
    })
    
    return {"status": "success", "message": "Update signal sent to agent"}

@router.get("/download-installer/{company_id}")
async def download_installer(
    company_id: str, 
    background_tasks: BackgroundTasks,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    Generates a pre-configured ZIP installer for a specific company.
    Includes the agent binaries and a customized install.bat.
    """
    from app.models.company import Company
    res = await db.execute(select(Company).where(Company.id == company_id))
    company = res.scalar_one_or_none()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    
    token = create_rmm_installation_token(company_id=str(company.id), company_name=company.name)
    
    # 2. Paths
    template_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "rmm_template")
    
    # 3. Create temporary ZIP
    temp_dir = tempfile.mkdtemp()
    zip_filename = f"rmm_installer_{company_id}.zip"
    zip_path = os.path.join(temp_dir, zip_filename)
    
    # Dynamically get server address from request and convert to WS/WSS
    base_url = str(request.base_url).rstrip('/')
    server_addr = base_url.replace('https://', 'wss://').replace('http://', 'ws://')
    
    # If it was just an IP or localhost without scheme, default to ws://
    if not server_addr.startswith('ws'):
        server_addr = f"ws://{server_addr}"
    
    try:
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as rmm_zip:
            # Add template files if they exist
            files_added = []
            if os.path.exists(template_dir):
                for root, dirs, files in os.walk(template_dir):
                    for file in files:
                        file_path = os.path.join(root, file)
                        arcname = os.path.relpath(file_path, template_dir)
                        rmm_zip.write(file_path, arcname)
                        files_added.append(arcname)
            
            # Create customized install_preconfigured.bat
            # 1. config.json
            config_data = {
                "server_url": server_addr,
                "install_token": token
            }
            rmm_zip.writestr("config.json", json.dumps(config_data, indent=4))

            import logging
            logger = logging.getLogger(__name__)
            logger.info(f"Generated ZIP for company {company_id}. Added {len(files_added)} files from template. Binary present: {'rmm_agent/rmm_agent.exe' in files_added}")

            # 2. install_preconfigured.bat
            # Check if rmm_agent.exe was actually added to the zip
            has_binaries = any("rmm_agent.exe" in f for f in files_added) or os.path.exists(os.path.join(template_dir, "rmm_agent", "rmm_agent.exe"))
            
            bat_content = f"""@echo off
setlocal enabledelayedexpansion
echo ==========================================
echo    RMM Agent Auto-Installer
echo ==========================================

:: Crucial: Change to the directory where the script is located
cd /d "%~dp0"

set "INSTALL_DIR=C:\\Program Files\\RMM_Agent"

:: Request Admin Privileges
net session >nul 2>&1
if %errorLevel% NEQ 0 (
    echo Requesting Administrator privileges...
    powershell -Command "Start-Process '%~dpnx0' -Verb RunAs"
    exit /b
)

echo.
echo [1/4] Stopping existing services...
schtasks /delete /tn "RMMAgentService" /f >nul 2>&1
taskkill /f /im rmm_agent.exe >nul 2>&1
taskkill /f /im watchdog.exe >nul 2>&1
timeout /t 2 /nobreak >nul

echo [2/4] Preparing directories...
mkdir "%INSTALL_DIR%" 2>nul
mkdir "%INSTALL_DIR%\\app_A" 2>nul
mkdir "%INSTALL_DIR%\\app_B" 2>nul
mkdir "%INSTALL_DIR%\\certs" 2>nul

echo app_A > "%INSTALL_DIR%\\active_partition.txt"

echo [3/4] Copying binaries and configuration...
:: Safety check for binaries using absolute paths relative to script
if not exist "%~dp0rmm_agent\\rmm_agent.exe" (
    echo [ERROR] Binaries missing in archive! 
    echo Please make sure you EXTRATED the ZIP file completely before running this script.
    echo Expected: %~dp0rmm_agent\\rmm_agent.exe
    pause
    exit /b
)

xcopy /y /e /i "%~dp0rmm_agent\\*" "%INSTALL_DIR%\\app_A\\" >nul
xcopy /y /e /i "%~dp0watchdog\\*" "%INSTALL_DIR%\\app_A\\" >nul
copy /y "%~dp0config.json" "%INSTALL_DIR%\\app_A\\" >nul

echo [4/4] Registering and starting service...
:: Create task for system startup
schtasks /create /f /tn "RMMAgentService" /ru "SYSTEM" /tr "'%INSTALL_DIR%\\app_A\\rmm_agent.exe'" /sc onstart /rl HIGHEST /IT
:: Add a backup trigger for user logon, runs every 15 minutes for 24 hours if not already running
schtasks /create /f /tn "RMMAgentService_OnLogon" /ru "SYSTEM" /tr "'%INSTALL_DIR%\\app_A\\rmm_agent.exe'" /sc onlogon /ri 15 /du 24:00 /IT /rl HIGHEST
:: Run the main service task immediately
schtasks /run /tn "RMMAgentService"

echo.
echo ==========================================
echo RMM Agent Installed successfully!
echo.
echo Verification:
echo 1. Check Task Scheduler for 'RMMAgentService' (should be Running).
echo 2. Wait 30 seconds and check the RMM Dashboard on the portal.
echo 3. Logs are located at: %INSTALL_DIR%\\app_A\\agent.log
echo ==========================================
pause
"""
            rmm_zip.writestr("install_preconfigured.bat", bat_content)

        background_tasks.add_task(shutil.rmtree, temp_dir)
        
        return FileResponse(
            path=zip_path,
            filename=zip_filename,
            media_type='application/zip'
        )
        
    except Exception as e:
        if os.path.exists(temp_dir):
            shutil.rmtree(temp_dir)
        raise HTTPException(status_code=500, detail=str(e))
