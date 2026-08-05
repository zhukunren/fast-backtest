from __future__ import annotations

import pytest

from data.data_loader import _quote_sql_identifier
from tools.strategy_authoring.security import validate_strategy_code_security


pytestmark = pytest.mark.unit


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
def build_panel_signals(df):
    df = df.copy()
    df["signal"] = 0
    return df
"""
    validate_strategy_code_security(code, source="unit_test_safe")


def test_strategy_security_rejects_unsafe_import():
    code = """
import os

def build_panel_signals(df):
    return df
"""
    with pytest.raises(ValueError, match="strategy_unsafe_import"):
        validate_strategy_code_security(code, source="unit_test_unsafe")


def test_strategy_security_rejects_builtins_getattr_bypass():
    code = """
b = __builtins__
imp = b["__import__"] if isinstance(b, dict) else getattr(b, "__import__")
os_mod = imp("os")

def build_panel_signals(df):
    return df
"""
    with pytest.raises(ValueError):
        validate_strategy_code_security(code, source="unit_test_bypass")
