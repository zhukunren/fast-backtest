from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNTIME_ROOTS = {"app", "backtest", "config", "core", "data", "runtime_lifecycle", "strategies", "trading"}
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
    "backtest.runners.fixed_rebalance",
    "backtest.netvalue.cash_execution",
    "backtest.netvalue.cash_lifecycle",
    "backtest.netvalue.cash_quotes",
    "backtest.risk.control",
    "backtest.risk.limits",
    "backtest.runners.single",
    "backtest.slot_broker",
    "backtest.broker.slot_risk_fills",
    "backtest.allocation.static",
    "core.market.positions",
    "core.numerics.windows_kernel",
}
# Canonical descriptor loading keeps authoring-only tools lazy.  The 2026-08-31
# owner split adds panel-contract, allocation-transition, result-projection, and
# mode-runner responsibilities to the real curve path while retiring the old
# ledger-rejections and standalone timing modules; the resulting 125-module
# budget is an explicit product-boundary change, not an exemption. Assessment
# projection remains lazy and is absent from this legacy+curve footprint.
# 2026-09-03: Added scheduler/resource, artifact protocol, and enum
# consolidation modules for parallelization feature (+4 modules to 129).
# 2026-09-04: The shared DecisionProgramExecutor now owns the canonical panel
# feature/signal stages (+1 module).
# 2026-09-05: StrategyPlan is owned by the already-loaded strategies.protocol
# contract, and the retired core.parallel helper was removed; no budget increase.
# 2026-09-10: The resident shared-plan path adds the node-cache contracts and
# implementations, Parquet cold-reader boundary, shared-plan/lowering and
# author adapter modules, plus the identity helper.  These are required by the
# curve path and are not optional engines or modes; keep the explicit budget
# increase tied to this product-boundary change.
# 2026-09-11: The panel-native storage/view split is now the canonical owner
# for the shared curve executor.  Both modules are required by PricePanel and
# ColumnStore and are not optional modes; keep their two-module delta explicit.
LEGACY_RUNTIME_MODULE_BUDGET = 139

pytestmark = [pytest.mark.integration, pytest.mark.slow]


def _legacy_runtime_modules() -> set[str]:
    script = f"""
import json
import os
from pathlib import Path
import sys
from types import ModuleType

import pandas as pd


class _CalendarClient:
    def trade_cal(self, *, exchange, start_date, end_date, is_open):
        del exchange
        if is_open != "1":
            raise AssertionError(f"expected open-day query, got {{is_open!r}}")
        start = pd.to_datetime(start_date, format="%Y%m%d", errors="raise")
        end = pd.to_datetime(end_date, format="%Y%m%d", errors="raise")
        days = pd.bdate_range(start, end)
        return pd.DataFrame({{"cal_date": days.strftime("%Y%m%d")}})


fake_tushare = ModuleType("tushare")
fake_tushare.pro_api = lambda token, **kwargs: _CalendarClient()
sys.modules["tushare"] = fake_tushare
os.environ["TUSHARE_TOKEN"] = "runtime-import-test-token"

from app.offline_smoke_service import run_offline_smoke_backtest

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
    if relative.parts[:1] == ("src",):
        relative = relative.relative_to("src")
    if relative.parts and relative.parts[0] in runtime_roots:
        modules.add(name)
print('RUNTIME_IMPORTS=' + json.dumps(sorted(modules)))
"""
    completed = subprocess.run(
        [sys.executable, "-c", script], cwd=str(ROOT), capture_output=True, text=True, check=True
    )
    prefix = "RUNTIME_IMPORTS="
    payload = next((line[len(prefix) :] for line in completed.stdout.splitlines() if line.startswith(prefix)), None)
    if payload is None:
        raise AssertionError(f"runtime import probe produced no payload: {completed.stdout!r}")
    return set(json.loads(payload))


def test_legacy_curve_runtime_does_not_load_optional_modes_or_engines() -> None:
    loaded = _legacy_runtime_modules()

    assert sorted(loaded & OPTIONAL_MODULES) == []
    assert not any(name.startswith("strategies.cross_section") for name in loaded)
    # These filesystem owners replaced a flat directory. Only docstring-only
    # initializers are discounted; every executable implementation still counts.
    owners = {
        "backtest.risk",
        "backtest.runners",
        "core.contracts",
        "core.frames",
        "core.market",
        "core.numerics",
        "core.panel",
        "core.research",
        "core.runtime",
    }
    for name in loaded & owners:
        initializer = (ROOT / "src").joinpath(*name.split("."), "__init__.py")
        body = ast.parse(initializer.read_text(encoding="utf-8")).body
        assert len(body) == 1 and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
        assert isinstance(body[0].value.value, str)
    assert not loaded.intersection({"core.array_ops", "core.dataframe_utils", "core.date_reduction"})
    assert len(loaded - owners) <= LEGACY_RUNTIME_MODULE_BUDGET, sorted(loaded)
