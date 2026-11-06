from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_DB: str
    DATABASE_URL: str | None = None
    
    SECRET_KEY: str = "default_secret"
    ENCRYPTION_KEY: str = "default_key"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 12  # 12 hours
    DEBUG: bool = False  # True returns tracebacks to clients; never in production
    SQL_ECHO: bool = False  # log every SQL statement (debugging only)
    
    REDIS_URL: str = "redis://localhost:6379/0"

    model_config = SettingsConfigDict(env_file=".env")

settings = Settings()


def weak_secrets() -> list[str]:
    """Names of the keys that are still the built-in defaults / too weak (checked when the API starts; audit 2026-11-06, L7)."""
    bad = []
    if settings.SECRET_KEY in ("default_secret", "") or len(settings.SECRET_KEY) < 32:
        bad.append("SECRET_KEY")          # signs every login token: with the default anyone can forge a token
    try:
        from cryptography.fernet import Fernet
        Fernet(settings.ENCRYPTION_KEY.encode())
    except Exception:
        bad.append("ENCRYPTION_KEY")      # must be a Fernet key; it protects the stored passwords
    return bad
