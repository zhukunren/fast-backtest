from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backtest.decisions import DecisionBatch, DecisionIdentity
from backtest.engines.broker import BrokerPreset
from backtest.engines.contracts import CLOSE_AGGREGATE, resolve_execution
from backtest.engines.vectorized import VectorizedPreset
from core.exceptions import DataValidationError
from core.panel.contracts import DecisionBatch as RawDecisionBatch

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.unit


def _signal_request(engine_id: str, decision: object) -> SimpleNamespace:
    return SimpleNamespace(
        engine_spec=SimpleNamespace(
            engine_id=engine_id,
            calculation=resolve_execution(engine_id, "curve").calculation,
            strategy_spec=object(),
            runtime_config=SimpleNamespace(),
        ),
        decision=decision,
        execution_policy=object(),
        risk_policy=object(),
        services=SimpleNamespace(logger=None, run_id=None, output_root=None, net_value_runtime=None),
        run_spec=SimpleNamespace(),
    )


def _engine_decision() -> DecisionBatch:
    from tests.support.panel_native_fixtures import make_panel_selection

    dates = pd.DatetimeIndex(["2024-01-02", "2024-01-03"])
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.1],
            "high": [10.2, 10.3],
            "low": [9.9, 10.0],
            "close": [10.1, 10.2],
            "volume": [1000.0, 1000.0],
        }
    )
    panel, selection = make_panel_selection(
        {"AAA.SZ": frame}, pd.DataFrame({"trade_date": [dates[0]], "stock_code": ["AAA.SZ"]})
    )
    return DecisionBatch(
        identity=DecisionIdentity(source="test"), selection=selection, quote_store=panel.quote_store(), trade_days=dates
    )


def test_signal_presets_reject_raw_panel_decision_batch() -> None:
    raw = RawDecisionBatch(buy_raw=np.zeros(1, dtype=bool), sell_raw=np.zeros(1, dtype=bool), columns={})

    with pytest.raises(DataValidationError, match="requires DecisionBatch"):
        VectorizedPreset("legacy", CLOSE_AGGREGATE).run(_signal_request("legacy", raw))
    with pytest.raises(DataValidationError, match="requires DecisionBatch"):
        BrokerPreset().run(_signal_request("broker", raw))


def test_engine_decision_batch_is_the_runtime_signal_contract() -> None:
    decision = _engine_decision()

    assert isinstance(decision, DecisionBatch)
    assert decision.selection.selected_rows.tolist() == [0]
    assert decision.quote_store.stock_codes == ("AAA.SZ",)
    assert decision.trade_days.equals(pd.DatetimeIndex(["2024-01-02", "2024-01-03"]))


def test_signal_engine_presets_have_no_retired_signal_decision_reference() -> None:
    for relative_path in (
        "src/backtest/decisions/contracts.py",
        "src/backtest/engines/vectorized.py",
        "src/backtest/engines/broker.py",
        "src/backtest/orchestration/runner.py",
    ):
        source = (ROOT / relative_path).read_text(encoding="utf-8")
        assert re.search(r"\bSignalDecision\b", source) is None, relative_path
        assert "DecisionBatch" in source, relative_path
