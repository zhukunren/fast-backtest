from __future__ import annotations

import re
from pathlib import Path


def test_ai_web_auth_system_removed() -> None:
    root = Path(__file__).resolve().parents[1]

    assert not (root / "ai" / "auth_system.py").exists()
    assert not (root / "ai" / "web_server.py").exists()


def test_data_update_tool_has_no_embedded_credentials() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "tools" / "update_data.py").read_text(encoding="utf-8")

    assert "DEFAULT_TS_TOKENS" not in text
    assert "7015194" not in text
    assert "64ff3490" not in text
    assert not re.search(r"""["'][0-9a-fA-F]{32,}["']""", text)
