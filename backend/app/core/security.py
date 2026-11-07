from datetime import datetime, timedelta
from typing import Optional, Union
from jose import jwt
from passlib.context import CryptContext
from app.core.config import settings
import uuid

from fastapi.security import OAuth2PasswordBearer

pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")
# auto_error off: the session may also arrive as the httpOnly cookie (dependencies.get_token_payload)
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token", auto_error=False)

# Browser sessions (security audit 2026-11-06, 2-M3): the SPA gets its session as an httpOnly cookie, so a script injected into
# the page cannot read the token. Bearer tokens stay for API clients and tests. A cookie-authenticated request that changes
# something must carry the header below (a custom header cannot be sent by another site without a CORS preflight = CSRF guard).
SESSION_COOKIE = "portal_session"
CLIENT_HEADER = "x-portal-client"
CLIENT_HEADER_VALUE = "web"

ALGORITHM = "HS256"

DUMMY_HASH = pwd_context.hash("not-a-real-password")      # verified for names that do not exist (login timing)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    now = datetime.utcnow()
    expire = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire, "iat": now, "jti": uuid.uuid4().hex})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=ALGORITHM)


def create_user_token(user, extra: Optional[dict] = None, expires: Optional[timedelta] = None) -> str:
    """Session token: sub = user id, ver = users.token_version (see dependencies.get_current_user); extra claims
    e.g. {"ing": "tunnel"} for a seamless remote-access login (services/remote_access.py)."""
    return create_access_token({"sub": str(user.id), "ver": user.token_version or 0, **(extra or {})}, expires)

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
