from __future__ import annotations

import re
from pathlib import Path

import pytest


def test_ai_web_auth_system_removed() -> None:
    root = Path(__file__).resolve().parents[1]

    assert not (root / "ai" / "auth_system.py").exists()
    assert not (root / "ai" / "web_server.py").exists()


@pytest.mark.parametrize(
    "relative",
    [
        "data/tushare_client.py",
        "tools/_support/data/panel_daily_catalog.py",
        "tools/_support/data/panel_daily_sources.py",
        "tools/update_panel_online.py",
    ],
)
def test_data_update_tool_has_no_embedded_credentials(relative: str) -> None:
    root = Path(__file__).resolve().parents[1]
    assert not (root / "tools/update_data.py").exists()
    text = (root / relative).read_text(encoding="utf-8")
    if any(fragment in text for fragment in ("DEFAULT_TS_TOKENS", "7015194", "64ff3490")):
        pytest.fail(f"{relative}: embedded legacy credential detected", pytrace=False)
    if re.search(r"""["'][0-9a-fA-F]{32,}["']""", text):
        pytest.fail(f"{relative}: embedded credential-shaped literal detected", pytrace=False)
