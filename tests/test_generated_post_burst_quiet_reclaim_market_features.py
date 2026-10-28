from __future__ import annotations

import numpy as np
import pandas as pd

from backtest.panel_native import ColumnStore, PanelView, PricePanel, apply_cross_section
from strategies.spec import get_advanced_strategy_spec, get_strategy_spec
from strategy_library.generated.codex_post_burst_quiet_reclaim import (
    MARKET_FEATURE_SOURCE_COLUMNS,
    Strategy,
    _compute_panel_signals,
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
    return run_panel_strategy(Strategy(), _panel_fixture(), spec=spec), get_advanced_strategy_spec(module=Strategy)


def _pre_signal_frame() -> tuple[pd.DataFrame, object]:
    spec = get_strategy_spec(module=Strategy)
    normalized = _panel_fixture().copy()
    normalized["stock_code"] = normalized["stock_code"].astype(str).str.strip().str.upper()
    normalized["trade_date"] = pd.to_datetime(normalized["trade_date"], errors="raise").dt.normalize()
    normalized.sort_values(["stock_code", "trade_date"], kind="mergesort", inplace=True)
    normalized.reset_index(drop=True, inplace=True)
    panel = PricePanel.from_frame(normalized)
    store = ColumnStore(panel)
    strategy = Strategy()
    store.register_features(strategy.compute_features(PanelView(panel, store)))
    apply_cross_section(panel, store, get_advanced_strategy_spec(module=Strategy).cross_section_specs)
    frame = panel.quote_store(store.columns).to_frame()
    return frame.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True), spec


def test_post_burst_panel_rank_store_produces_declared_features() -> None:
    run, spec = _ranked_panel()
    ranked = run.signal_frame()

    assert tuple(item.source_col for item in spec.cross_section_specs if item.method == "rank") == (
        "pbqr_score_xs",
        "burst_score_xs",
    )
    assert tuple(name for item in spec.cross_section_specs if item.method == "rank" for name in item.output_names) == (
        "pbqr_rank",
        "pbqr_pct_rank",
        "pbqr_rank_count",
        "burst_rank",
        "burst_pct_rank",
        "burst_rank_count",
    )
    assert tuple(item.output_col for item in spec.cross_section_specs if item.method != "rank") == BREADTH_COLUMNS
    for col in MARKET_FEATURE_SOURCE_COLUMNS:
        assert col in ranked.columns
    for col in (*BREADTH_COLUMNS, "pbqr_rank", "burst_rank"):
        assert col in run.pre_signal_names


def test_post_burst_ranked_breadth_matches_panel_features() -> None:
    run, spec = _ranked_panel()
    actual = run.signal_frame()
    for aggregate in (item for item in spec.cross_section_specs if item.method != "rank"):
        expected = (
            pd.to_numeric(actual[aggregate.source_col], errors="coerce")
            .groupby(actual["trade_date"], sort=False)
            .transform(aggregate.method)
        )
        np.testing.assert_allclose(
            actual[aggregate.output_col].to_numpy(dtype=float),
            expected.to_numpy(dtype=float),
            rtol=1e-12,
            atol=1e-12,
            equal_nan=True,
        )


def test_post_burst_market_scores_are_recomputed_after_injection() -> None:
    source, _spec = _pre_signal_frame()
    _buy, _sell, result = _compute_panel_signals(source)

    regime = (
        (
            1.0 * source["pos_ratio"].clip(lower=0.0, upper=1.0)
            + 2.2 * source["strong_ratio"].clip(lower=0.0, upper=0.25)
            + 4.0 * source["limit_ratio"].clip(lower=0.0, upper=0.12)
            + 4.0 * source["median_ret_5"].clip(lower=-0.08, upper=0.12)
            + 2.0 * source["median_ret_20"].clip(lower=-0.15, upper=0.25)
        )
        .fillna(0.0)
        .to_numpy(dtype=float)
    )
    expected = np.maximum(
        source["pbqr_score_xs"].to_numpy(dtype=float) + 0.40 * regime,
        source["burst_score_xs"].to_numpy(dtype=float) + 0.55 * regime + 1.0,
    )

    np.testing.assert_allclose(
        result["score"].to_numpy(dtype=float),
        np.nan_to_num(expected, nan=-1e9, posinf=-1e9, neginf=-1e9),
        rtol=1e-12,
        atol=1e-12,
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
