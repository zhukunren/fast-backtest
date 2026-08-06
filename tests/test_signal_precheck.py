from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from backtest.panel_native import PricePanel, precheck_tradable_rows


pytestmark = pytest.mark.unit


def _fake_cfg():
    run = SimpleNamespace(precheck_tradable_topn=True)
    trade_constraints = SimpleNamespace(
        require_next_bar=True,
        enable_no_trade_day=True,
        enable_limit=False,
        limit_up_pct=0.1,
        limit_down_pct=0.1,
        enable_volume_limit=False,
        max_participation_rate=1.0,
    )
    return SimpleNamespace(run=run, trade_constraints=trade_constraints)


def test_precheck_filters_signal_when_volume_column_missing():
    price_df = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.0],
            "high": [10.2, 10.0],
            "low": [9.8, 10.0],
            "close": [10.0, 10.0],
            "direction": ["", ""],
        }
    )

    cfg = _fake_cfg()
    panel = PricePanel.from_frame(price_df)
    out, diagnostics = precheck_tradable_rows(
        panel.quote_store(),
        np.array([0], dtype=np.int64),
        cfg=cfg,
        execution_policy=SimpleNamespace(buy_timing="next_open"),
        end_eval="2024-01-03",
    )

    assert len(out) == 0
    assert diagnostics["drop_no_trade"] == 1


def test_precheck_filters_zero_volume_execution_bar():
    price_df = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "stock_code": ["AAA.SZ", "AAA.SZ"],
            "open": [10.0, 10.0],
            "high": [10.2, 10.0],
            "low": [9.8, 10.0],
            "close": [10.0, 10.0],
            "direction": ["", ""],
            "volume": [1000, 0],
        }
    )

    cfg = _fake_cfg()
    panel = PricePanel.from_frame(price_df)
    out, diagnostics = precheck_tradable_rows(
        panel.quote_store(),
        np.array([0], dtype=np.int64),
        cfg=cfg,
        execution_policy=SimpleNamespace(buy_timing="next_open"),
        end_eval="2024-01-03",
    )

    assert len(out) == 0
    assert diagnostics["drop_no_trade"] == 1
