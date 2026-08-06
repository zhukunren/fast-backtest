from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import numpy as np
import pandas as pd
import pytest

from core.constants import SIGNAL_COL_BUY_RAW, SIGNAL_COL_DIRECTION
from strategies.spec import get_strategy_spec
from strategies.templates import template
from strategy_library.builtin import codex_focus_medium_frontier_ge2 as focus_medium
from strategy_library.custom import limitup_gene_pullback_board_top2 as limitup_pullback
from strategy_library.validated import codex_volatility_squeeze_reversal_2x2 as squeeze_reversal
from tests_support.panel_native_fixtures import run_panel_strategy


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


def _run_strategy(module: object, frame: pd.DataFrame):
    strategy = module.Strategy()
    return run_panel_strategy(
        strategy,
        frame,
        spec=get_strategy_spec(module=strategy),
    )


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
        first = _run_strategy(focus_medium, shuffled).signal_frame()
        second = _run_strategy(focus_medium, shuffled).signal_frame()
        expected = _run_strategy(focus_medium, ordered).signal_frame()

    pd.testing.assert_frame_equal(first, second)
    pd.testing.assert_frame_equal(_canonical(first), _canonical(expected))
    assert first["score"].notna().all()
    assert set(first[SIGNAL_COL_DIRECTION].unique()) <= {"", "buy", "sell"}


def test_limitup_panel_strategy_is_order_invariant_and_repeatable() -> None:
    ordered = _price_frame()
    shuffled = ordered.sample(frac=1.0, random_state=20260726).reset_index(drop=True)

    with _timing_disabled(limitup_pullback.STRATEGY_META):
        first = _run_strategy(limitup_pullback, shuffled).signal_frame()
        second = _run_strategy(limitup_pullback, shuffled).signal_frame()
        expected = _run_strategy(limitup_pullback, ordered).signal_frame()

    pd.testing.assert_frame_equal(first, second)
    pd.testing.assert_frame_equal(first, expected)
    assert first["trade_date"].is_monotonic_increasing
    assert first["score"].notna().all()
    assert set(first[SIGNAL_COL_DIRECTION].unique()) <= {"", "buy", "sell"}


def test_panel_and_single_strategies_reject_duplicate_keys() -> None:
    frame = _price_frame(rows=80)
    duplicate = pd.concat([frame, frame.iloc[[20]]], ignore_index=True)

    with _timing_disabled(focus_medium.STRATEGY_META), pytest.raises(ValueError, match="duplicate"):
        _run_strategy(focus_medium, duplicate)
    with _timing_disabled(limitup_pullback.STRATEGY_META), pytest.raises(ValueError, match="duplicate"):
        _run_strategy(limitup_pullback, duplicate)


def test_validated_panel_features_are_order_invariant_and_prefix_causal() -> None:
    panel = _two_stock_panel()
    shuffled = panel.sample(frac=1.0, random_state=20260726).reset_index(drop=True)

    ordered_features = _run_strategy(squeeze_reversal, panel).feature_frame()
    shuffled_features = _run_strategy(squeeze_reversal, shuffled).feature_frame()
    pd.testing.assert_frame_equal(_canonical(shuffled_features), _canonical(ordered_features))

    prefix_dates = sorted(panel["trade_date"].unique())[:110]
    prefix = panel.loc[panel["trade_date"].isin(prefix_dates)].copy()
    prefix_features = _canonical(_run_strategy(squeeze_reversal, prefix).feature_frame())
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
    with _timing_disabled(squeeze_reversal.STRATEGY_META):
        first = _run_strategy(squeeze_reversal, panel).signal_frame()
        second = _run_strategy(squeeze_reversal, panel).signal_frame()

    pd.testing.assert_frame_equal(first, second)
    assert first["score"].notna().all()
    assert not first.groupby("stock_code", sort=False).tail(1)[SIGNAL_COL_BUY_RAW].any()

    duplicate = pd.concat([panel, panel.iloc[[0]]], ignore_index=True)
    with pytest.raises(ValueError, match=r"duplicate stock_code\+trade_date"):
        _run_strategy(squeeze_reversal, duplicate)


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

    warmup = _run_strategy(template, frame.iloc[:20].copy())
    result = warmup.signal_frame()
    assert not warmup.buy_raw.any()
    assert len(warmup.sell_raw) == len(result) == 20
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

    strategy = template.Strategy()
    market = run_panel_strategy(
        strategy,
        frame.copy(),
        spec=get_strategy_spec(module=strategy),
    ).feature_frame().loc[
        :, ["trade_date", "stock_code", "mf_rank_score", "mf_is_up", "mf_is_strong"]
    ]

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
