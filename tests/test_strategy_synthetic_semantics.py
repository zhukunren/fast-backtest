from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import numpy as np
import pandas as pd
import pytest

from core.constants import SIGNAL_COL_BUY, SIGNAL_COL_DIRECTION
from strategies.templates import template
from strategy_library.builtin import codex_focus_medium_frontier_ge2 as focus_medium
from strategy_library.custom import limitup_gene_pullback_board_top2 as limitup_pullback
from strategy_library.validated import codex_volatility_squeeze_reversal_2x2 as squeeze_reversal


pytestmark = pytest.mark.unit


def _price_frame(*, rows: int = 140, stock_code: str = "300001.SZ") -> pd.DataFrame:
    step = np.arange(rows, dtype="float64")
    close = 10.0 + step * 0.055 + np.sin(step / 6.0) * 0.12
    open_ = close * (1.0 - 0.004 * np.cos(step / 5.0))
    return pd.DataFrame(
        {
            "trade_date": pd.bdate_range("2024-01-02", periods=rows),
            "stock_code": stock_code,
            "stock_name": "synthetic",
            "open": open_,
            "high": np.maximum(open_, close) * 1.025,
            "low": np.minimum(open_, close) * 0.975,
            "close": close,
            "volume": 1_000_000.0 + (step % 11) * 25_000.0,
            "amount": close * (1_000_000.0 + (step % 11) * 25_000.0) / 1000.0,
        }
    )


def _two_stock_panel(*, rows: int = 140) -> pd.DataFrame:
    first = _price_frame(rows=rows, stock_code="300001.SZ")
    second = _price_frame(rows=rows, stock_code="600001.SH")
    second = second.copy()
    second[["open", "high", "low", "close"]] *= 1.35
    second["volume"] *= 0.8
    second["amount"] = second["close"] * second["volume"] / 1000.0
    return pd.concat([first, second], ignore_index=True)


def _canonical(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)


@contextmanager
def _timing_disabled(meta: dict[str, object]) -> Iterator[None]:
    original = {
        key: meta.get(key)
        for key in ("use_index_timing", "use_board_timing", "require_board_member")
    }
    meta.update(
        {
            "use_index_timing": False,
            "use_board_timing": False,
            "require_board_member": False,
        }
    )
    try:
        yield
    finally:
        meta.update(original)


def test_panel_strategy_is_order_invariant_and_repeatable() -> None:
    ordered = _price_frame()
    shuffled = ordered.sample(frac=1.0, random_state=20260726).reset_index(drop=True)

    with _timing_disabled(focus_medium.STRATEGY_META):
        first_features = focus_medium.build_panel_features(shuffled)
        first = focus_medium.build_panel_signals(first_features)
        second = focus_medium.build_panel_signals(
            focus_medium.build_panel_features(shuffled)
        )
        expected = focus_medium.build_panel_signals(
            focus_medium.build_panel_features(ordered)
        )

    pd.testing.assert_frame_equal(first, second)
    pd.testing.assert_frame_equal(_canonical(first), _canonical(expected))
    assert first["score"].notna().all()
    assert set(first[SIGNAL_COL_DIRECTION].unique()) <= {"", "buy", "sell"}


def test_limitup_panel_strategy_is_order_invariant_and_repeatable() -> None:
    ordered = _price_frame()
    shuffled = ordered.sample(frac=1.0, random_state=20260726).reset_index(drop=True)

    with _timing_disabled(limitup_pullback.STRATEGY_META):
        first = limitup_pullback.build_panel_signals(
            limitup_pullback.build_panel_features(shuffled)
        )
        second = limitup_pullback.build_panel_signals(
            limitup_pullback.build_panel_features(shuffled)
        )
        expected = limitup_pullback.build_panel_signals(
            limitup_pullback.build_panel_features(ordered)
        )

    pd.testing.assert_frame_equal(first, second)
    pd.testing.assert_frame_equal(first, expected)
    assert first["trade_date"].is_monotonic_increasing
    assert first["score"].notna().all()
    assert set(first[SIGNAL_COL_DIRECTION].unique()) <= {"", "buy", "sell"}


def test_panel_and_single_strategies_reject_duplicate_keys() -> None:
    frame = _price_frame(rows=80)
    duplicate = pd.concat([frame, frame.iloc[[20]]], ignore_index=True)

    with _timing_disabled(focus_medium.STRATEGY_META), pytest.raises(ValueError, match="duplicate"):
        focus_medium.build_panel_features(duplicate)
    with _timing_disabled(limitup_pullback.STRATEGY_META), pytest.raises(ValueError, match="duplicate"):
        limitup_pullback.build_panel_features(duplicate)


def test_validated_panel_features_are_order_invariant_and_prefix_causal() -> None:
    panel = _two_stock_panel()
    shuffled = panel.sample(frac=1.0, random_state=20260726).reset_index(drop=True)

    ordered_features = squeeze_reversal.build_panel_features(panel)
    shuffled_features = squeeze_reversal.build_panel_features(shuffled)
    pd.testing.assert_frame_equal(_canonical(shuffled_features), _canonical(ordered_features))

    prefix_dates = sorted(panel["trade_date"].unique())[:110]
    prefix = panel.loc[panel["trade_date"].isin(prefix_dates)].copy()
    prefix_features = _canonical(squeeze_reversal.build_panel_features(prefix))
    full_prefix = _canonical(
        ordered_features.loc[ordered_features["trade_date"].isin(prefix_dates)].copy()
    )
    shared = [column for column in squeeze_reversal.FEATURE_COLUMNS if column in prefix_features]
    pd.testing.assert_frame_equal(
        prefix_features[["trade_date", "stock_code", *shared]],
        full_prefix[["trade_date", "stock_code", *shared]],
    )


def test_validated_panel_signals_are_stable_and_reject_duplicate_keys() -> None:
    panel = _two_stock_panel()
    first = squeeze_reversal.build_panel_signals(panel)
    second = squeeze_reversal.build_panel_signals(panel)

    pd.testing.assert_frame_equal(first, second)
    assert first["score"].notna().all()
    assert not first.groupby("stock_code", sort=False).tail(1)[SIGNAL_COL_BUY].any()

    duplicate = pd.concat([panel, panel.iloc[[0]]], ignore_index=True)
    with pytest.raises(ValueError, match=r"duplicate stock_code\+trade_date"):
        squeeze_reversal.build_panel_features(duplicate)


def test_template_features_are_prefix_causal_and_warmup_is_not_a_candidate() -> None:
    frame = _price_frame()
    prefix_rows = 100
    prefix = template.feature_engine(frame.iloc[:prefix_rows].copy())
    full_prefix = template.feature_engine(frame.copy()).iloc[:prefix_rows].reset_index(drop=True)

    feature_columns = [
        "ret_1",
        "momentum_20",
        "momentum_60",
        "ma10",
        "ma20",
        "ma60",
        "volatility_20",
        "volume_ma20",
        "volume_ratio",
        "moneyflow_5",
    ]
    pd.testing.assert_frame_equal(prefix[feature_columns], full_prefix[feature_columns])

    buy_cond, sell_cond, result = template.build_strategy_signals(frame.iloc[:20].copy())
    assert not buy_cond.any()
    assert len(sell_cond) == len(result) == 20
    assert (result["score"] == -1e9).all()


def test_template_priority_orders_candidates_and_sinks_non_candidates() -> None:
    frame = pd.DataFrame(
        {
            "ma20": [12.0, 11.0, 20.0],
            "ma60": [10.0, 10.0, 10.0],
            "momentum_20": [0.20, 0.05, 0.70],
            "volume_ratio": [1.5, 1.0, 3.0],
            "volatility_20": [0.02, 0.08, 0.01],
        }
    )
    buy_cond = pd.Series([True, True, False])

    result = template.priority_score(frame, buy_cond, pd.Series(False, index=frame.index))

    assert result.loc[0, "score"] > result.loc[1, "score"]
    assert result.loc[2, "score"] == -1e9


def test_template_declared_market_features_and_timing_hooks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(template.STRATEGY_META, "use_market_features", True)
    monkeypatch.setitem(
        template.STRATEGY_META,
        "market_rank_specs",
        [
            {
                "feature_col": "mf_rank_score",
                "rank_col": "mf_rank",
                "pct_col": "mf_pct_rank",
                "count_col": "mf_rank_count",
                "ascending": False,
            }
        ],
    )
    monkeypatch.setitem(
        template.STRATEGY_META,
        "market_aggregate_specs",
        [{"source_col": "mf_is_up", "output_col": "market_pos_ratio", "agg": "mean"}],
    )
    monkeypatch.setitem(template.STRATEGY_META, "market_feature_passthrough_cols", ["mf_is_strong"])
    frame = _price_frame(rows=80)

    market = template.build_panel_feature_sources(frame.copy())

    assert list(market.columns) == [
        "trade_date",
        "stock_code",
        "mf_rank_score",
        "mf_is_up",
        "mf_is_strong",
    ]
    assert market["mf_rank_score"].notna().all()
    assert set(market["mf_is_up"].dropna().unique()) <= {0.0, 1.0}

    index_signal = template.build_index_timing_signal(frame)
    board_signal = template.build_board_timing_signal(frame)
    assert not index_signal.iloc[:59].any()
    assert index_signal.iloc[-1]
    assert not board_signal.iloc[:59].any()
    assert board_signal.iloc[-1]
