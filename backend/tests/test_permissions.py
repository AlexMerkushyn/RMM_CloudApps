"""Unit tests for the permission catalog, validation, anti-escalation helpers and password policy."""
import pytest

from app.core.passwords import password_problem
from app.core.permissions import (
    PERMISSION_KEYS, InvalidPermissions, all_levels, convert_legacy, exceeding_keys, module_enabled,
    normalize_permissions,
)


def test_normalize_fills_missing_keys_with_none():
    perms = normalize_permissions({"companies": "read"})
    assert set(perms) == set(PERMISSION_KEYS)
    assert perms["companies"] == "read" and perms["users"] == "none"


@pytest.mark.parametrize("raw", [
    {"management": "write"},            # legacy key
    {"_access": "write"},               # legacy root
    {"companies": "admin"},             # unknown level
    {"users.audit": "write"},           # level not allowed for this key
    {"system.modules": "read"},
])
def test_normalize_rejects_invalid(raw):
    with pytest.raises(InvalidPermissions):
        normalize_permissions(raw)


def test_exceeding_keys():
    mine = normalize_permissions({"users": "write", "companies": "read"})
    assert exceeding_keys(normalize_permissions({"companies": "read"}), mine) == []
    assert exceeding_keys(normalize_permissions({"companies": "write"}), mine) == ["companies"]
    assert "users.groups" in exceeding_keys(all_levels("write"), mine)


def test_all_levels_respects_allowed_levels():
    top = all_levels("write")
    assert top["users.audit"] == "read" and top["system.modules"] == "write"
    assert all_levels("read")["system.modules"] == "none"


def test_convert_legacy_tree():
    legacy = {"_access": "none", "management": "write", "users": "write",
              "portfolio": {"_access": "read", "kb": "write", "network_map": "none"}}
    new = convert_legacy(legacy)
    assert new["companies"] == "write" and new["system.backup"] == "write"
    # management no longer implies control over groups or modules
    assert new["users.groups"] == "none" and new["system.modules"] == "none"
    assert new["portfolio.kb"] == "write" and new["portfolio.network_map"] == "none"
    assert new["portfolio.employees"] == "read" and new["portfolio.notes"] == "read"
    assert new["users.audit"] == "read"


def test_convert_legacy_root_access_and_inherit():
    new = convert_legacy({"_access": "read", "portfolio": {"_access": "inherit"}})
    assert new["portfolio.kb"] == "read" and new["domains"] == "read"


def test_module_switches():
    ms = {"internal_kms": False, "portfolio": {"enabled": True, "submodules": {"kb": False}}}
    assert not module_enabled(ms, "internal_kms")
    assert not module_enabled(ms, "kb")
    assert module_enabled(ms, "employees") and module_enabled(ms, None) and module_enabled({}, "domain_tracking")
    assert not module_enabled({"portfolio": {"enabled": False}}, "diagram")


@pytest.mark.parametrize("pw,ok", [
    ("short", False),
    ("1234567890", False),
    ("aaaaaaaaaaaa", False),
    (" leading-space-pw", False),
    ("alex-is-great-2026", False),   # contains the username
    ("Correct-Horse-7", True),
])
def test_password_policy(pw, ok):
    assert (password_problem(pw, "alex") is None) is ok
