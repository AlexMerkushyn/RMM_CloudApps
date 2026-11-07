"""The API refuses default / invalid keys (security audit 2026-11-06, L7)."""
from cryptography.fernet import Fernet

from app.core import config


def test_weak_secrets_detected(monkeypatch):
    monkeypatch.setattr(config.settings, "SECRET_KEY", "default_secret")
    monkeypatch.setattr(config.settings, "ENCRYPTION_KEY", "default_key")
    assert config.weak_secrets() == ["SECRET_KEY", "ENCRYPTION_KEY"]
    monkeypatch.setattr(config.settings, "SECRET_KEY", "x" * 40)
    monkeypatch.setattr(config.settings, "ENCRYPTION_KEY", Fernet.generate_key().decode())
    assert config.weak_secrets() == []
