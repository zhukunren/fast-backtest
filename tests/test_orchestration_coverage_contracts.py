from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from backtest.orchestration.mode_runners import StageTimer, build_assess_stock_scope


pytestmark = pytest.mark.unit


def test_stage_timer_disabled_is_a_noop() -> None:
    timer = StageTimer(enabled=False)
    with timer.measure("ignored"):
        pass
    timer.add_many({"ignored": 1.0})
    assert timer.summary() == []
    assert timer.snapshot() == {}


def test_stage_timer_enabled_accumulates_sorted_measurements() -> None:
    timer = StageTimer(enabled=True)
    with timer.measure("z-stage"):
        pass
    with timer.measure("a-stage"):
        pass
    timer.add_many({"z-stage": 2.0, "b-stage": 3.0})
    assert [item.split("=", 1)[0] for item in timer.summary()] == ["a-stage", "b-stage", "z-stage"]
    assert timer.snapshot()["b-stage"] == 3.0
    assert timer.snapshot()["z-stage"] >= 2.0


def test_build_assess_stock_scope_handles_empty_and_distinct_stock_rows() -> None:
    empty_selection = SimpleNamespace(selected_rows=np.array([], dtype=np.int64))
    empty_quote_store = SimpleNamespace(
        index=SimpleNamespace(stock_id_by_row=np.array([], dtype=np.int64)),
        stock_codes=(),
    )
    assert build_assess_stock_scope(empty_selection, empty_quote_store) == (None, 0)

    selection = SimpleNamespace(selected_rows=np.array([0, 1, 2], dtype=np.int64))
    quote_store = SimpleNamespace(
        index=SimpleNamespace(stock_id_by_row=np.array([1, 1, 2], dtype=np.int64)),
        stock_codes=("AAA.SZ", "BBB.SZ", "CCC.SZ"),
    )
    assert build_assess_stock_scope(selection, quote_store) == ({"BBB.SZ", "CCC.SZ"}, 2)
