from __future__ import annotations

from pathlib import Path
from uuid import uuid4


def pytest_configure(config):
    if config.option.basetemp is None:
        root = Path(__file__).resolve().parents[3] / "output" / "tools" / "strategy_lab_tests"
        root.mkdir(parents=True, exist_ok=True)
        target = root / uuid4().hex
        if target.exists() or target.resolve().parent != root.resolve():
            raise RuntimeError("unsafe test temporary directory")
        config.option.basetemp = target
