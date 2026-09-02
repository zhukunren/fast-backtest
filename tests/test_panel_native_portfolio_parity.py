from __future__ import annotations

from pathlib import Path

import pandas as pd

from tests_support.broker_fixtures import (
    make_broker_cfg,
    make_broker_spec,
    make_execution_policy,
)
from tests_support.panel_native_fixtures import run_broker_portfolio_from_frames
from trading.market_rules import limit_price


def _quotes(
    stock_code: str,
    *,
    opens: list[float],
    closes: list[float],
    volumes: list[float],
    directions: list[str],
) -> pd.DataFrame:
    dates = pd.bdate_range("2024-01-02", periods=len(opens))
    return pd.DataFrame(
        {
            "trade_date": dates,
            "stock_code": [stock_code] * len(dates),
            "open": opens,
            "high": [max(open_, close) for open_, close in zip(opens, closes)],
            "low": [min(open_, close) for open_, close in zip(opens, closes)],
            "close": closes,
            "volume": volumes,
            "direction": directions,
        }
    )


def test_panel_native_broker_financial_parity_truth_table(tmp_path: Path) -> None:
    dates = pd.bdate_range("2024-01-02", periods=5)
    locked_down = limit_price(10.0, 0.098, side="down")
    frames = {
        "AAA.SZ": _quotes(
            "AAA.SZ",
            opens=[10.0, 10.0, 10.0, 10.0, 10.0],
            closes=[10.0, 10.0, 10.0, 10.0, 10.0],
            volumes=[1_000.0, 0.0, 1_000.0, 1_000.0, 1_000.0],
            directions=["buy", "", "", "", ""],
        ),
        "BBB.SZ": _quotes(
            "BBB.SZ",
            opens=[10.0, 10.0, locked_down, 8.0, 8.0],
            closes=[10.0, 10.0, locked_down, 8.0, 8.0],
            volumes=[1_000.0] * 5,
            directions=["buy", "", "sell", "", ""],
        ),
        "CCC.SZ": _quotes(
            "CCC.SZ",
            opens=[10.0, 10.0, 11.0, 11.0, 12.0],
            closes=[10.0, 10.0, 11.0, 11.0, 12.0],
            volumes=[1_000.0] * 5,
            directions=["buy", "", "", "", ""],
        ),
    }
    selected = pd.DataFrame(
        {
            "trade_date": [dates[0]] * 3,
            "stock_code": ["AAA.SZ", "BBB.SZ", "CCC.SZ"],
            "score": [3.0, 2.0, 1.0],
        }
    )
    cfg = make_broker_cfg(tmp_path, enable_no_trade_day=True)
    cfg.portfolio.max_positions = 2
    cfg.portfolio.force_close_mode = "mark_to_market"
    cfg.trade_constraints.enable_limit = True
    cfg.transaction_cost.enable = True
    cfg.transaction_cost.commission_rate = 0.01
    cfg.transaction_cost.stamp_duty_rate = 0.02

    result = run_broker_portfolio_from_frames(
        selected,
        dates.tolist(),
        price_frames=frames,
        cfg=cfg,
        spec=make_broker_spec(),
        execution_policy=make_execution_policy(),
    )

    fills = result.fills_df.loc[
        :,
        ["trade_date", "stock_code", "side", "qty", "price", "commission", "stamp_tax", "note"],
    ].reset_index(drop=True)
    expected_fills = pd.DataFrame(
        {
            "trade_date": ["2024-01-03", "2024-01-03", "2024-01-08"],
            "stock_code": ["BBB.SZ", "CCC.SZ", "BBB.SZ"],
            "side": ["buy", "buy", "sell"],
            "qty": [50, 49, 50],
            "price": [10.0, 10.0, 8.0],
            "commission": [5.0, 4.9, 4.0],
            "stamp_tax": [0.0, 0.0, 8.0],
            "note": ["", "", ""],
        }
    )
    pd.testing.assert_frame_equal(fills, expected_fills, check_exact=True)

    curve = result.merged_df.loc[
        :,
        ["trade_date", "equity", "cash", "position_value", "net_value", "sum_net_value"],
    ]
    assert curve["trade_date"].tolist() == dates.tolist()
    assert curve["sum_net_value"].tolist() == [
        1.0,
        0.9901,
        0.9901,
        0.9391,
        0.9761,
    ]
    assert float(curve.iloc[-1]["cash"]) == 388.1
    assert float(curve.iloc[-1]["position_value"]) == 588.0
    assert result.daily_position_snapshots[-1]["positions"] == [
        {
            "stock_code": "CCC.SZ",
            "qty": 49,
            "close": 12.0,
            "current_quote_valid": True,
            "open": 12.0,
            "high": 12.0,
            "low": 12.0,
            "execution_close": 12.0,
            "volume": 1000.0,
            "pre_close": 11.0,
            "stock_name": None,
        }
    ]
