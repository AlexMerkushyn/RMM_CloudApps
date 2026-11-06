"""The stored secret goes only to the stored target (security audit 2026-11-06, M1)."""
import pytest
from fastapi import HTTPException

from app.core.secret_guard import same_target, secret_for_test


def test_same_target_ignores_case_and_trailing_slash():
    assert same_target(["https://P.example.com/", "u"], ["https://p.example.com", "u"])
    assert not same_target(["https://evil.example", "u"], ["https://p.example.com", "u"])
    assert not same_target(["https://p.example.com", "other"], ["https://p.example.com", "u"])
    assert same_target([993], ["993"])


def test_secret_fallback_only_for_the_stored_target():
    assert secret_for_test("typed", "stored", False) == "typed"          # a typed secret is always used
    assert secret_for_test("", "stored", True) == "stored"
    assert secret_for_test(None, None, True) == ""
    with pytest.raises(HTTPException) as e:
        secret_for_test("", "stored", False)
    assert e.value.status_code == 400
