"""Five-up streak, large-turnover, sixth-day bearish-drop signal study."""
from __future__ import annotations
from strategies.api import build_shared_panel_feature_graph

import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    build_board_time_ok as _build_board_time_ok,
    build_index_time_ok,
    compute_feature_batch,
    compute_signal_batch,
)


# The requested study is run once for each of these horizons by changing this
# single value while keeping the strategy module and backtest contract fixed.
HOLD_DAYS = 5

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "name": "codex_2024_now_5up_bear_drop",
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
    ],
    "price_columns": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
    ],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 128,
    "portfolio_num_i": 1,
    "use_market_features": False,
    "market_rank_specs": [],
    "market_aggregate_specs": [],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {
        "enable_nv": False,
        "enable_dd": False,
    },
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share",
    "timeframe": "daily",
    "signal_window": "2024-01-01 onward",
}

STRATEGY_DESCRIPTION = {
    "entry": (
        "The sixth session after five consecutive bullish sessions, with daily amount above "
        "CNY 1 billion, a bearish candle, and a close-to-close drop greater than 1.5%."
    ),
    "drop": "The sixth-session close is more than 1.5% below the prior close.",
    "bearish_candle": "The sixth-session close is below its open.",
    "exit": "Fixed close exit after the configured holding horizon.",
    "execution": "Signal after close, next-session open entry, fixed-horizon close exit.",
}

STRATEGY_LIMITS: dict[str, int] = {}


def _sorted_panel(df: pd.DataFrame) -> pd.DataFrame:
    return df.sort_values(
        ["stock_code", "trade_date"],
        kind="mergesort",
    ).reset_index(drop=True).copy()


def _build_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    out = _sorted_panel(df)
    codes = out["stock_code"]
    is_up = out["close"].gt(out["open"])
    up_count = (
        is_up.astype("int8")
        .groupby(codes, sort=False)
        .rolling(5, min_periods=5)
        .sum()
        .reset_index(level=0, drop=True)
    )
    five_up = up_count.eq(5)
    prior_five_up = five_up.groupby(codes, sort=False).shift(1, fill_value=False)

    previous_close = out["close"].groupby(codes, sort=False).shift(1)
    daily_return = out["close"].div(previous_close.where(previous_close.ne(0))).sub(1.0)
    bearish_candle = out["close"].lt(out["open"])
    drop_gt_1_5 = daily_return.lt(-0.015)

    large_turnover = pd.to_numeric(out["amount"], errors="coerce").gt(1_000_000)
    entry_signal = prior_five_up.fillna(False) & large_turnover & bearish_candle & drop_gt_1_5

    out["five_up"] = five_up.fillna(False)
    out["prior_five_up"] = prior_five_up.fillna(False)
    out["daily_return"] = daily_return.replace([float("inf"), float("-inf")], pd.NA).fillna(0.0)
    out["bearish_candle"] = bearish_candle.fillna(False)
    out["drop_gt_1_5"] = drop_gt_1_5.fillna(False)
    out["entry_signal"] = entry_signal.fillna(False)
    out["candidate_priority"] = (
        pd.to_numeric(out["amount"], errors="coerce")
        .replace([float("inf"), float("-inf")], pd.NA)
        .fillna(-1.0)
        .astype(float)
    )
    return out


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    return _build_panel_features(df)


def _compute_panel_signals(
    df: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = _sorted_panel(df)
    buy_cond = out["entry_signal"].fillna(False).astype(bool)
    sell_cond = (
        buy_cond.groupby(out["stock_code"], sort=False)
        .shift(HOLD_DAYS, fill_value=False)
        .fillna(False)
        .astype(bool)
    )
    out["candidate_priority"] = (
        pd.to_numeric(out["candidate_priority"], errors="coerce")
        .replace([float("inf"), float("-inf")], pd.NA)
        .fillna(-1.0)
        .astype(float)
    )
    return buy_cond, sell_cond, out


def build_time_ok(stock_code: str) -> pd.DataFrame:
    return build_index_time_ok(
        strategy_meta=STRATEGY_META,
        build_index_timing_signal=lambda index_df: pd.Series(
            True,
            index=index_df.index,
            dtype=bool,
        ),
        stock_code=stock_code,
    )


def build_board_time_ok(board_code: str) -> pd.DataFrame:
    return _build_board_time_ok(
        strategy_meta=STRATEGY_META,
        build_board_timing_signal=lambda board_df: pd.Series(
            True,
            index=board_df.index,
            dtype=bool,
        ),
        board_code=board_code,
    )


class Strategy(BaseStrategy):
    USE_SHARED_FEATURE_PLAN = True
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(
            panel,
            _compute_panel_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)

    build_time_ok = staticmethod(build_time_ok)
    build_board_time_ok = staticmethod(build_board_time_ok)


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="strategy_library.generated.codex_2024_now_5up_large_shadow",
    input_names=("open", "high", "low", "close", "volume", "amount"),
    output_names=("five_up", "prior_five_up", "daily_return", "bearish_candle", "drop_gt_1_5", "entry_signal", "candidate_priority"),
    output_dtypes={"five_up": "bool", "prior_five_up": "bool", "bearish_candle": "bool", "drop_gt_1_5": "bool", "entry_signal": "bool"},
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
