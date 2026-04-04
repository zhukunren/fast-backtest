import json
from datetime import datetime

import pytest

from ai.auth_system import SimpleAuthSystem
from ai.strategy_security import validate_strategy_code_security
from data.data_loader import _quote_sql_identifier


def test_create_user_stores_hashed_password(tmp_path):
    users_file = tmp_path / "users.json"
    auth = SimpleAuthSystem(users_file)

    assert auth.create_user("alice", "s3cr3t", "Alice", "alice@example.com")

    users = json.loads(users_file.read_text(encoding="utf-8"))
    stored = users["alice"]["password"]
    assert stored != "s3cr3t"
    assert stored.startswith("pbkdf2_sha256$")

    assert auth.authenticate("alice", "s3cr3t") is not None
    assert auth.authenticate("alice", "wrong-password") is None


def test_plaintext_password_is_migrated_on_startup(tmp_path):
    users_file = tmp_path / "users.json"
    users_file.write_text(
        json.dumps(
            {
                "legacy": {
                    "password": "legacy123",
                    "username": "Legacy User",
                    "role": "user",
                    "created_at": "2026-01-01T00:00:00",
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    auth = SimpleAuthSystem(users_file)
    users = json.loads(users_file.read_text(encoding="utf-8"))
    assert users["legacy"]["password"].startswith("pbkdf2_sha256$")
    assert auth.authenticate("legacy", "legacy123") is not None


def test_password_migration_skips_malformed_user_records(tmp_path):
    users_file = tmp_path / "users.json"
    users_file.write_text(
        json.dumps(
            {
                "broken": "not-a-user-dict",
                "legacy": {
                    "password": "legacy123",
                    "username": "Legacy User",
                    "role": "user",
                    "created_at": "2026-01-01T00:00:00",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    auth = SimpleAuthSystem(users_file)
    users = json.loads(users_file.read_text(encoding="utf-8"))

    assert users["broken"] == "not-a-user-dict"
    assert users["legacy"]["password"].startswith("pbkdf2_sha256$")
    assert auth.authenticate("broken", "not-a-user-dict") is None
    assert auth.authenticate("legacy", "legacy123") is not None


def test_malformed_pbkdf2_password_does_not_fallback_to_plaintext_auth(tmp_path):
    users_file = tmp_path / "users.json"
    users_file.write_text(
        json.dumps(
            {
                "broken_hash": {
                    "password": "pbkdf2_sha256$broken",
                    "username": "Broken Hash",
                    "role": "user",
                    "created_at": "2026-01-01T00:00:00",
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    auth = SimpleAuthSystem(users_file)

    assert auth.authenticate("broken_hash", "pbkdf2_sha256$broken") is None


def test_inactive_user_cannot_authenticate(tmp_path):
    users_file = tmp_path / "users.json"
    auth = SimpleAuthSystem(users_file)
    assert auth.create_user("bob", "pwd123", "Bob", "bob@example.com")

    users = json.loads(users_file.read_text(encoding="utf-8"))
    users["bob"]["is_active"] = False
    users_file.write_text(json.dumps(users, ensure_ascii=False, indent=2), encoding="utf-8")

    assert auth.authenticate("bob", "pwd123") is None
    assert auth.is_user_active("bob") is False


def test_authenticate_tolerates_malformed_created_at(tmp_path):
    users_file = tmp_path / "users.json"
    auth = SimpleAuthSystem(users_file)
    assert auth.create_user("carol", "pwd123", "Carol", "carol@example.com")

    users = json.loads(users_file.read_text(encoding="utf-8"))
    users["carol"]["created_at"] = "not-a-datetime"
    users_file.write_text(json.dumps(users, ensure_ascii=False, indent=2), encoding="utf-8")

    profile = auth.authenticate("carol", "pwd123")

    assert profile is not None
    assert profile.user_id == "carol"
    assert isinstance(profile.created_at, datetime)


def test_vip_role_updates_skip_malformed_user_records(tmp_path):
    users_file = tmp_path / "users.json"
    users_file.write_text(
        json.dumps({"broken": "not-a-user-dict"}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    auth = SimpleAuthSystem(users_file)

    assert auth.upgrade_to_vip("broken") is False
    assert auth.downgrade_to_user("broken") is False

    users = json.loads(users_file.read_text(encoding="utf-8"))
    assert users["broken"] == "not-a-user-dict"


@pytest.mark.parametrize(
    ("identifier", "allow_dot", "expected"),
    [
        ("000001_SZ", False, "`000001_SZ`"),
        ("ths_7000001_ti", False, "`ths_7000001_ti`"),
        ("7000001.ti", True, "`7000001.ti`"),
    ],
)
def test_quote_sql_identifier_accepts_whitelist(identifier, allow_dot, expected):
    assert _quote_sql_identifier(identifier, kind="table", allow_dot=allow_dot) == expected


@pytest.mark.parametrize(
    "identifier",
    ["", "a b", "a;b", "a`b", "a/b", "a\\b", "../table", "name--comment"],
)
def test_quote_sql_identifier_rejects_unsafe(identifier):
    with pytest.raises(ValueError):
        _quote_sql_identifier(identifier, kind="table", allow_dot=True)


def test_strategy_security_accepts_safe_code():
    code = """
def trade_function(df):
    df = df.copy()
    df["signal"] = 0
    return df
"""
    validate_strategy_code_security(code, source="unit_test_safe")


def test_strategy_security_rejects_unsafe_import():
    code = """
import os

def trade_function(df):
    return df
"""
    with pytest.raises(ValueError, match="strategy_unsafe_import"):
        validate_strategy_code_security(code, source="unit_test_unsafe")


def test_strategy_security_rejects_builtins_getattr_bypass():
    code = """
b = __builtins__
imp = b["__import__"] if isinstance(b, dict) else getattr(b, "__import__")
os_mod = imp("os")

def trade_function(df):
    return df
"""
    with pytest.raises(ValueError):
        validate_strategy_code_security(code, source="unit_test_bypass")
