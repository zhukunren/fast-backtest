from __future__ import annotations

import pytest

from strategies.code_security import validate_strategy_code_security

pytestmark = pytest.mark.unit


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
