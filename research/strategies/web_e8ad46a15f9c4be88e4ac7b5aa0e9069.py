"""Daily A-share trend strategy emphasizing stable, lower-volatility names."""

from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    apply_guardrails,
    build_shared_panel_feature_graph,
    compute_feature_batch,
    compute_signal_batch,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "web_e8ad46a15f9c4be88e4ac7b5aa0e9069",
    "hypothesis": "Confirmed medium-term uptrends with restrained realized volatility can provide a more stable "
    "A-share daily basket; cross-sectional quality ranking and engine-owned drawdown scaling "
    "limit exposure.",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority", "+low_volatility_rank", "+momentum_rank"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {
        "enable_nv": False,
        "enable_dd": True,
        "warn_dd": -0.08,
        "danger_dd": -0.15,
        "lock_dd": -0.22,
        "dd_ratios": [1.0, 0.75, 0.4, 0.0],
    },
    "cross_section_specs": [
        {
            "source_col": "volatility_20",
            "output_col": "low_volatility_rank",
            "pct_col": "low_volatility_pct_rank",
            "count_col": "low_volatility_rank_count",
            "method": "rank",
            "rank_method": "ordinal",
            "ascending": True,
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_momentum",
            "output_col": "momentum_rank",
            "pct_col": "momentum_pct_rank",
            "count_col": "momentum_rank_count",
            "method": "rank",
            "rank_method": "ordinal",
            "ascending": False,
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
        {
            "source_col": "mf_is_up",
            "output_col": "market_up_ratio",
            "method": "mean",
            "sample": {"finite_only": False, "group_missing": "keep"},
        },
    ],
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share",
    "timeframe": "daily",
    "risk_profile": "drawdown_controlled_trend",
}

STRATEGY_DESCRIPTION: dict[str, str] = {
    "entry": (
        "Buy after two consecutive closes above a rising 20-day average that is above the 60-day average; "
        "require strong positive 20-day and 60-day momentum, a favorable cross-sectional momentum rank, "
        "restrained realized volatility, and supportive market breadth."
    ),
    "exit": (
        "Exit on an 8% close-to-prior-20-day-peak trailing decline, a 20-day rally of at least 15% followed by "
        "a short-term reversal, or two consecutive closes below the 20-day average."
    ),
    "ranking": (
        "Rank eligible names by a balanced combination of lower realized volatility and stronger medium-term "
        "momentum; candidate_priority is a finite same-day TopN ordering score, not a portfolio weight."
    ),
    "risk": (
        "The engine scales new exposure to 75%, 40%, and 0% when portfolio drawdown reaches -8%, -15%, and -22%. "
        "Single-stock exits use causal market prices and do not read broker cost basis."
    ),
    "data_assumptions": (
        "Signals use information available after each daily close and execute through the fixed next-bar engine. "
        "All rolling and shifted values are computed within stock after stable stock/date ordering."
    ),
}

STRATEGY_LIMITS: dict[str, int] = {}


def _rolling_mean(frame: pd.DataFrame, column: str, window: int) -> pd.Series:
    return frame.groupby("stock_code", sort=False)[column].transform(
        lambda values: values.rolling(window, min_periods=window).mean()
    )


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    """Build aligned stock-local features from the framework's sorted panel."""
    out = df.loc[:, ["stock_code", "trade_date"]].copy()
    grouped = df.groupby("stock_code", sort=False)

    # The sealed panel is stable-sorted by stock_code and trade_date before this hook.
    ret_1 = grouped["close"].pct_change(1)
    ret_5 = grouped["close"].pct_change(5)
    ret_20 = grouped["close"].pct_change(20)
    ret_60 = grouped["close"].pct_change(60)
    ma_10 = _rolling_mean(df, "close", 10)
    ma_20 = _rolling_mean(df, "close", 20)
    ma_60 = _rolling_mean(df, "close", 60)
    out["ret_5"] = ret_5.astype("float32")
    out["ret_20"] = ret_20.astype("float32")
    out["ret_60"] = ret_60.astype("float32")
    out["ma_10"] = ma_10.astype("float32")
    out["ma_20"] = ma_20.astype("float32")
    out["ma_60"] = ma_60.astype("float32")
    out["ma_20_slope_10"] = (ma_20 / ma_20.groupby(df["stock_code"], sort=False).shift(10) - 1.0).astype("float32")
    out["volatility_20"] = (
        ret_1.groupby(df["stock_code"], sort=False)
        .transform(lambda values: values.rolling(20, min_periods=20).std(ddof=0))
        .astype("float32")
    )
    out["prior_peak_20"] = (
        grouped["close"].transform(lambda values: values.shift(1).rolling(20, min_periods=15).max()).astype("float32")
    )
    out["mf_momentum"] = (0.75 * ret_60 + 0.25 * ret_20).astype("float32")
    out["mf_is_up"] = ret_1.gt(0.0).where(ret_1.notna(), False).astype("float32")
    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """Apply trend confirmation, cross-sectional ranking, and causal exits."""
    out = df.copy(deep=False)
    grouped = out.groupby("stock_code", sort=False)
    close = pd.to_numeric(out["close"], errors="coerce")
    close_prev = grouped["close"].shift(1)
    ma_20_prev = grouped["ma_20"].shift(1)
    ma_60_prev = grouped["ma_60"].shift(1)
    ret_20 = pd.to_numeric(out["ret_20"], errors="coerce")
    ret_5 = pd.to_numeric(out["ret_5"], errors="coerce")
    volatility = pd.to_numeric(out["volatility_20"], errors="coerce")
    momentum_pct = pd.to_numeric(out["momentum_pct_rank"], errors="coerce")
    low_vol_pct = pd.to_numeric(out["low_volatility_pct_rank"], errors="coerce")
    breadth = pd.to_numeric(out["market_up_ratio"], errors="coerce")
    history_ok = out["ma_60"].notna().to_numpy(dtype=bool, copy=False)
    buy_cond = history_ok & ret_20.notna().to_numpy(dtype=bool, copy=False)
    buy_cond &= volatility.notna().to_numpy(dtype=bool, copy=False)
    buy_cond &= out["ret_60"].to_numpy(copy=False) > 0.04
    buy_cond &= close.to_numpy(copy=False) > out["ma_20"].to_numpy(copy=False)
    buy_cond &= close_prev.to_numpy(copy=False) > ma_20_prev.to_numpy(copy=False)
    buy_cond &= out["ma_20"].to_numpy(copy=False) > out["ma_60"].to_numpy(copy=False)
    buy_cond &= out["ma_20_slope_10"].to_numpy(copy=False) > 0.01
    buy_cond &= ret_20.to_numpy(copy=False) > 0.0
    buy_cond &= volatility.to_numpy(copy=False) < 0.045
    buy_cond &= low_vol_pct.to_numpy(copy=False) <= 0.60
    buy_cond &= momentum_pct.to_numpy(copy=False) <= 0.45
    buy_cond &= breadth.to_numpy(copy=False) >= 0.30

    trailing_stop = close.to_numpy(copy=False) <= out["prior_peak_20"].to_numpy(copy=False) * 0.88
    profit_reversal = (
        (out["ret_60"].to_numpy(copy=False) >= 0.35)
        & (close.to_numpy(copy=False) < out["ma_10"].to_numpy(copy=False))
        & (ret_5.to_numpy(copy=False) < 0.0)
    )
    trend_failure = (close.to_numpy(copy=False) < out["ma_60"].to_numpy(copy=False)) & (
        close_prev.to_numpy(copy=False) < ma_60_prev.to_numpy(copy=False)
    )
    sell_cond = trailing_stop | profit_reversal | trend_failure

    score = 0.40 * (1.0 - low_vol_pct.to_numpy(copy=False))
    score += 0.50 * (1.0 - momentum_pct.to_numpy(copy=False))
    score += 0.5 * np.clip(out["ma_20_slope_10"].to_numpy(copy=False), -0.10, 0.10)
    score = np.nan_to_num(score, nan=-1e9, posinf=-1e9, neginf=-1e9)
    score[~buy_cond] = -1e9
    out["candidate_priority"] = score
    buy_series = pd.Series(buy_cond, index=out.index, dtype=bool, copy=False)
    sell_series = pd.Series(sell_cond, index=out.index, dtype=bool, copy=False)
    return apply_guardrails(out, buy_series, sell_series, STRATEGY_META["sort_spec"])


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)


FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="web_e8ad46a15f9c4be88e4ac7b5aa0e9069",
    input_names=("close",),
    output_names=(
        "ret_5",
        "ret_20",
        "ret_60",
        "ma_10",
        "ma_20",
        "ma_60",
        "ma_20_slope_10",
        "volatility_20",
        "prior_peak_20",
        "mf_momentum",
        "mf_is_up",
    ),
)
Strategy.FEATURE_GRAPH = FEATURE_GRAPH
