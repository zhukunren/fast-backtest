from __future__ import annotations

from pathlib import Path


def test_ai_web_auth_system_removed() -> None:
    root = Path(__file__).resolve().parents[1]

    assert not (root / "ai" / "auth_system.py").exists()
    assert not (root / "ai" / "web_server.py").exists()
