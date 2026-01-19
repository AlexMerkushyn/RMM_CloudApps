from cryptography.fernet import Fernet
from app.core.config import settings

def get_cipher_suite():
    return Fernet(settings.ENCRYPTION_KEY.encode())

def encrypt_password(password: str) -> bytes:
    cipher_suite = get_cipher_suite()
    return cipher_suite.encrypt(password.encode())

def decrypt_password(encrypted: bytes) -> str:
    cipher_suite = get_cipher_suite()
    return cipher_suite.decrypt(encrypted).decode()
