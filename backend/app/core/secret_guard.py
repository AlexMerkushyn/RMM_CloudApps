"""Stored secrets are never sent to a target the caller typed (security audit 2026-11-06, M1).

The «test connection» buttons take the host / URL / user from the form and, when the password field is empty, used to fall back
to the stored (decrypted) secret — so anybody with write access to the settings could point the form at his own server and
receive the secret. The fallback is now allowed only when the typed target is the stored one; otherwise the secret must be typed again.
"""
from fastapi import HTTPException

CHANGED_MSG = "שונתה כתובת השרת או המשתמש — יש להזין את הסיסמה/הסוד מחדש לפני הבדיקה"


def norm(v) -> str:
    return str(v if v is not None else "").strip().lower().rstrip("/")


def same_target(typed: list, stored: list) -> bool:
    """True when every typed value equals the stored one (case-insensitive, trailing slash ignored)."""
    return all(norm(a) == norm(b) for a, b in zip(typed, stored))


def secret_for_test(typed: str | None, stored: str | None, same: bool) -> str:
    """The typed secret; else the stored one only for the stored target; else a 400 (nothing leaves the portal)."""
    typed = (typed or "").strip()
    if typed:
        return typed
    if not same:
        raise HTTPException(status_code=400, detail=CHANGED_MSG)
    return stored or ""
