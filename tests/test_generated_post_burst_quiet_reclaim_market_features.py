from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.spec import get_strategy_spec
from strategy_library.generated.codex_post_burst_quiet_reclaim import (
    MARKET_FEATURE_SOURCE_COLUMNS,
    Strategy,
)
from tests_support.panel_native_fixtures import StrategyPanelRun, run_panel_strategy


BREADTH_COLUMNS = ("pos_ratio", "strong_ratio", "limit_ratio", "median_ret_5", "median_ret_20")


def _panel_fixture() -> pd.DataFrame:
    dates = pd.date_range("2024-01-02", periods=150, freq="D")
    rows: list[dict[str, object]] = []
    for code, base, drift, wave, vol_base in (
        ("300001.SZ", 10.0, 0.045, 0.18, 1_000_000.0),
        ("688001.SH", 20.0, 0.030, -0.12, 1_500_000.0),
        ("600000.SH", 15.0, 0.020, 0.08, 2_000_000.0),
    ):
        for idx, trade_date in enumerate(dates):
            close = base + idx * drift + np.sin(idx / 5.0) * wave
            open_price = close * (0.995 + (idx % 5) * 0.001)
            volume = vol_base + idx * 1000.0
            rows.append(
                {
                    "trade_date": trade_date,
                    "stock_code": code,
                    "open": open_price,
                    "high": max(open_price, close) * (1.010 + (idx % 3) * 0.001),
                    "low": min(open_price, close) * (0.990 - (idx % 4) * 0.001),
                    "close": close,
                    "volume": volume,
                    "amount": volume * close / 1000.0,
                }
            )
    return pd.DataFrame(rows)


def _ranked_panel() -> tuple[StrategyPanelRun, object]:
    spec = get_strategy_spec(module=Strategy)
    return run_panel_strategy(Strategy(), _panel_fixture(), spec=spec), spec


def test_post_burst_panel_rank_store_produces_declared_features() -> None:
    run, spec = _ranked_panel()
    ranked = run.signal_frame()

    assert tuple(item.feature_col for item in spec.market_rank_specs) == (
        "pbqr_score_xs",
        "burst_score_xs",
    )
    assert tuple(
        name
        for item in spec.market_rank_specs
        for name in (item.rank_col, item.pct_col, item.count_col)
    ) == (
        "pbqr_rank",
        "pbqr_pct_rank",
        "pbqr_rank_count",
        "burst_rank",
        "burst_pct_rank",
        "burst_rank_count",
    )
    assert tuple(item.output_col for item in spec.market_aggregate_specs) == BREADTH_COLUMNS
    for col in MARKET_FEATURE_SOURCE_COLUMNS:
        assert col in ranked.columns
    for col in (*BREADTH_COLUMNS, "pbqr_rank", "burst_rank"):
        assert col in run.pre_signal_names


def test_post_burst_ranked_breadth_matches_panel_features() -> None:
    run, spec = _ranked_panel()
    actual = run.signal_frame()
    for aggregate in spec.market_aggregate_specs:
        expected = pd.to_numeric(actual[aggregate.source_col], errors="coerce").groupby(
            actual["trade_date"],
            sort=False,
        ).transform(aggregate.agg)
        np.testing.assert_allclose(
            actual[aggregate.output_col].to_numpy(dtype=float),
            expected.to_numpy(dtype=float),
            rtol=1e-12,
            atol=1e-12,
            equal_nan=True,
        )


def test_post_burst_panel_signals_are_deterministic() -> None:
    first, _spec = _ranked_panel()
    second, _spec = _ranked_panel()
    first_frame = first.signal_frame()
    second_frame = second.signal_frame()

    pd.testing.assert_frame_equal(first_frame, second_frame)
    assert not first_frame.duplicated(["trade_date", "stock_code"]).any()
    assert {"buy_signal_raw", "sell_signal_raw", "score"}.issubset(first_frame.columns)
    assert first.buy_raw.dtype == bool
    assert first.sell_raw.dtype == bool
