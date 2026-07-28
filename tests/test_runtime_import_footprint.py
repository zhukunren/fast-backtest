from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_ROOTS = {
    "app",
    "backtest",
    "config",
    "core",
    "data",
    "integrations",
    "runtime_lifecycle",
    "strategies",
    "trading",
}
OPTIONAL_MODULES = {
    "backtest.broker",
    "backtest.broker.engine",
    "backtest.broker.plan",
    "backtest.broker.portfolio_allocator",
    "backtest.broker.result",
    "backtest.broker.risk_fills",
    "backtest.broker.runner",
    "backtest.engines.broker",
    "backtest.engines.rebalance",
    "backtest.evaluation.assess",
    "backtest.evaluation.topn_signal_segments",
    "backtest.fixed_rebalance_runner",
    "backtest.netvalue.cash_execution",
    "backtest.netvalue.cash_lifecycle",
    "backtest.netvalue.cash_quotes",
    "backtest.single_runner",
    "backtest.slot_broker",
    "backtest.slot_broker_risk_fills",
    "backtest.static_allocation",
}
# Canonical descriptor loading adds the public API, advanced contract, descriptor,
# protocol, and runtime-requirement owners. Authoring-only tools remain lazy.
LEGACY_RUNTIME_MODULE_BUDGET = 123

pytestmark = [pytest.mark.integration, pytest.mark.slow]


def _legacy_runtime_modules() -> set[str]:
    script = f"""
import json
from pathlib import Path
import sys

from tests_support.offline_smoke_support import run_offline_smoke_backtest

run_offline_smoke_backtest()
root = Path.cwd().resolve()
runtime_roots = {sorted(RUNTIME_ROOTS)!r}
modules = set()
for name, module in tuple(sys.modules.items()):
    raw_path = getattr(module, '__file__', None)
    if not raw_path:
        continue
    try:
        relative = Path(raw_path).resolve().relative_to(root)
    except (OSError, ValueError):
        continue
    if relative.parts and relative.parts[0] in runtime_roots:
        modules.add(name)
print('RUNTIME_IMPORTS=' + json.dumps(sorted(modules)))
"""
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    prefix = "RUNTIME_IMPORTS="
    payload = next(
        (line[len(prefix) :] for line in completed.stdout.splitlines() if line.startswith(prefix)),
        None,
    )
    if payload is None:
        raise AssertionError(f"runtime import probe produced no payload: {completed.stdout!r}")
    return set(json.loads(payload))


def test_legacy_curve_runtime_does_not_load_optional_modes_or_engines() -> None:
    loaded = _legacy_runtime_modules()

    assert sorted(loaded & OPTIONAL_MODULES) == []
    assert len(loaded) <= LEGACY_RUNTIME_MODULE_BUDGET, sorted(loaded)
