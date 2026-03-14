from fastapi import APIRouter, Depends, HTTPException, status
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
from app.dependencies import get_current_admin_user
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
    current_user: User = Depends(get_current_admin_user), 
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
    current_user: User = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db)
):
    """Returns a list of registered RMM devices for a specific company."""
    result = await db.execute(select(RMMDevice).where(RMMDevice.company_id == company_id))
    devices = result.scalars().all()
    return devices
