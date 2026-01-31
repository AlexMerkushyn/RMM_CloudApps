from datetime import datetime, timedelta
from typing import Optional, Union
from jose import jwt
from passlib.context import CryptContext
from app.core.config import settings

from fastapi.security import OAuth2PasswordBearer

pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token")

ALGORITHM = "HS256"

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

# Keep existing encryption for SMTP passwords if needed (Fernet)
from cryptography.fernet import Fernet
def get_cipher_suite():
    return Fernet(settings.ENCRYPTION_KEY.encode())

def encrypt_password(password: str) -> bytes:
    cipher_suite = get_cipher_suite()
    return cipher_suite.encrypt(password.encode())

def decrypt_password(encrypted: bytes) -> str:
    cipher_suite = get_cipher_suite()
    return cipher_suite.decrypt(encrypted).decode()
