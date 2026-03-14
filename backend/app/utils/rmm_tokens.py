from datetime import datetime, timedelta
from typing import Optional
from jose import jwt
from app.core.config import settings

ALGORITHM = "HS256"

def create_rmm_installation_token(company_id: str, company_name: str, expires_delta: Optional[timedelta] = None) -> str:
    """Creates a short-lived token used by the agent for initial registration."""
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        # Default to 24 hours validity for an installation token
        expire = datetime.utcnow() + timedelta(hours=24)
        
    to_encode = {
        "sub": "rmm_install",
        "company_id": str(company_id),
        "company_name": company_name,
        "exp": expire,
        "iat": datetime.utcnow()
    }
    
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def verify_rmm_installation_token(token: str) -> dict:
    """Verifies the installation token and returns the payload data."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
        if payload.get("sub") != "rmm_install":
            raise ValueError("Invalid token subject")
        return payload
    except Exception as e:
        raise ValueError(f"Invalid or expired installation token: {str(e)}")
