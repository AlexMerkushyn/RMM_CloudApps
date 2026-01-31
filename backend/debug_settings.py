from app.core.config import settings
import os

print(f"Current working directory: {os.getcwd()}")
print(f"Loading settings from .env: {settings.model_config.get('env_file')}")
print(f"DATABASE_URL: {settings.DATABASE_URL}")
print(f"SECRET_KEY: {settings.SECRET_KEY}")
