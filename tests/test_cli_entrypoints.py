from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import main as main_module
import web.__main__ as web_main_module


pytestmark = pytest.mark.unit


def test_main_entrypoint_loads_run_application_lazily(monkeypatch) -> None:
    seen = {"called": False}

    def _fake_run_application() -> int:
        seen["called"] = True
        return 7

    monkeypatch.setattr(main_module, "_load_run_application", lambda: _fake_run_application)

    rc = main_module.main()

    assert seen["called"] is True
    assert rc == 7


def test_web_module_entrypoint_loads_server_main_lazily(monkeypatch) -> None:
    seen = {"called": False}

    def _fake_web_main() -> None:
        seen["called"] = True

    monkeypatch.setattr(web_main_module, "_load_web_server_main", lambda: _fake_web_main)

    web_main_module._load_web_server_main()()

    assert seen["called"] is True
