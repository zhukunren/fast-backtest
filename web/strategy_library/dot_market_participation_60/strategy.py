"""Pre-registered causal composite; same 3x3 account, no NAV combination."""

from __future__ import annotations

import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SignalBatch,
    compute_feature_batch,
    compute_signal_batch,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "cross_section",
    "name": "dot_market_participation_60",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 3,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}
STRATEGY_SEMANTICS = {"strategy_type": "rule", "market": "A_share", "timeframe": "daily"}
STRATEGY_DESCRIPTION = {
    "family": "composite_release_absorption_pulse_state",
    "hypothesis": "Release, post-climax repair and post-pulse continuation entries may fill idle capacity; last qualifying technical event selects exit rule.",
    "alternative": "Keep release alone to avoid repair opportunity cost and technical mode changes during an open holding.",
    "limitations": "Composite research candidate, not an independent proven cluster; mode changes follow technical signals, never actual fills; pulse events can shorten an existing release holding. No historical date/stock choices.",
}


def _lag(values: pd.Series, codes: pd.Series, periods: int = 1) -> pd.Series:
    return values.groupby(codes, sort=False).shift(periods)


def _mean(values: pd.Series, codes: pd.Series, window: int) -> pd.Series:
    return values.groupby(codes, sort=False).transform(lambda x: x.rolling(window, min_periods=window).mean())


def _high(values: pd.Series, codes: pd.Series, window: int) -> pd.Series:
    return values.groupby(codes, sort=False).transform(lambda x: x.rolling(window, min_periods=window).max())


def _low(values: pd.Series, codes: pd.Series, window: int) -> pd.Series:
    return values.groupby(codes, sort=False).transform(lambda x: x.rolling(window, min_periods=window).min())


def _release_features(df: pd.DataFrame) -> pd.DataFrame:
    c, h, low, v = df["close"], df["high"], df["low"], df["volume"]
    codes = df["stock_code"]
    prior = _lag(c, codes)
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    out["range10"] = (_high(h, codes, 10) - _low(low, codes, 10)) / _mean(c, codes, 10)
    out["prior_width"] = _lag(out["range10"], codes)
    out["prior_high"] = _lag(_high(h, codes, 10), codes)
    out["ma20"] = _mean(c, codes, 20)
    out["volume_ratio"] = v / _lag(_mean(v, codes, 10), codes).replace(0, float("nan"))
    out["distance"] = c / out["ma20"] - 1
    out["trend60"] = _mean(c, codes, 60)
    out["momentum60"] = c / _lag(c, codes, 60) - 1
    eligible = v > 0
    breadth_flag = (c > out["trend60"]).where(eligible).astype(float)
    out["breadth60"] = breadth_flag.groupby(df["trade_date"], sort=False).transform("mean")
    out["day_return"] = c / prior - 1
    out["market_day_return"] = (
        out["day_return"].where(eligible).groupby(df["trade_date"], sort=False).transform("median")
    )
    out["ma5_exit"] = _mean(c, codes, 5)
    return out


def _release_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy(deep=False)
    buy = (
        (out["day_return"] > 0.10)
        & (out["day_return"] - out["market_day_return"] > 0.08)
        & (out["prior_width"] < 0.12)
        & (out["momentum60"] > 0.05)
        & (out["momentum60"] < 0.4)
        & (out["close"] > out["prior_high"])
        & (out["volume_ratio"] > 1.5)
        & (out["volume"] > 0)
        & (out["close"] > 0)
    )
    buy = buy & (out["breadth60"] > 0.55) & (out["close"] > out["trend60"])
    sell = (out["close"] < out["trend60"] * 0.97) | (out["distance"] > 0.30)
    out["candidate_priority"] = out["momentum60"] / out["prior_width"].replace(0, float("nan"))
    return buy.fillna(False).astype(bool), sell.fillna(False).astype(bool), out


def _absorption_features(df: pd.DataFrame) -> pd.DataFrame:
    c, h, low, v = df["close"], df["high"], df["low"], df["volume"]
    codes = df["stock_code"]
    prior = _lag(c, codes)
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    out["day_return"] = c / prior - 1
    out["return20"] = c / _lag(c, codes, 20) - 1
    out["volume_ratio"] = v / _lag(_mean(v, codes, 20), codes).replace(0, float("nan"))
    out["close_location"] = (c - low) / (h - low).replace(0, float("nan"))
    out["ma10"] = _mean(c, codes, 10)
    eligible = v > 0
    climax = (
        (out["day_return"] < -0.08)
        & (out["return20"] < -0.10)
        & (out["volume_ratio"] > 2)
        & ((h - low) / prior > 0.10)
        & (out["close_location"] > 0.25)
        & eligible
    )
    # Episode references are technical features, never account/fill/position state.
    out["climax_low"] = low.where(climax).groupby(codes, sort=False).ffill()
    out["climax_volume"] = v.where(climax).groupby(codes, sort=False).ffill()
    dates = pd.Series(sorted(df["trade_date"].unique()))
    market_ordinal = pd.Series(range(len(dates)), index=dates)
    day_index = df["trade_date"].map(market_ordinal)
    event_index = day_index.where(climax).groupby(codes, sort=False).ffill()
    out["event_age"] = day_index - event_index
    out["contiguous_event_window"] = (
        ((out["event_age"] == 1) & (day_index - _lag(day_index, codes, 1) == 1))
        | ((out["event_age"] == 2) & (day_index - _lag(day_index, codes, 2) == 2))
        | ((out["event_age"] == 3) & (day_index - _lag(day_index, codes, 3) == 3))
    )
    out["quiet_ratio"] = v / out["climax_volume"].replace(0, float("nan"))
    return out


def _absorption_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy(deep=False)
    buy = (
        out["contiguous_event_window"]
        & (out["event_age"] >= 1)
        & (out["event_age"] <= 3)
        & (out["quiet_ratio"] < 0.6)
        & (out["day_return"] > 0)
        & (out["close"] > out["open"])
        & (out["low"] >= out["climax_low"])
        & (out["close"] < out["ma10"] * 1.03)
        & (out["volume"] > 0)
    )
    sell = (out["close"] < out["climax_low"]) | (out["close"] > out["ma10"] * 1.03)
    out["candidate_priority"] = out["close_location"] / out["quiet_ratio"].replace(0, float("nan"))
    return buy.fillna(False).astype(bool), sell.fillna(False).astype(bool), out


def _compute_panel_features(df: pd.DataFrame, params) -> pd.DataFrame:
    out = _release_features(df)
    absorption = _absorption_features(df)
    for column in absorption:
        if column not in ("trade_date", "stock_code"):
            out["abs_" + column] = absorption[column]
    pulse = _pulse_features(df, params)
    for column in pulse:
        if column not in ("trade_date", "stock_code"):
            out["pulse_" + column] = pulse[column]
    return out


def _compute_panel_signals(df: pd.DataFrame, params) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy(deep=False)
    release_buy, release_sell, release = _release_signals(df)
    absorption_frame = df.copy(deep=False)
    for column in df:
        if column.startswith("abs_"):
            absorption_frame[column[4:]] = df[column]
    absorption_buy, absorption_sell, absorption = _absorption_signals(absorption_frame)
    pulse_frame = df.copy(deep=False)
    for column in df:
        if column.startswith("pulse_"):
            pulse_frame[column[6:]] = df[column]
    pulse_buy, pulse_sell, pulse = _pulse_signals(pulse_frame, params)
    # Last qualifying technical event, not a fill, account, or position record.
    event_kind = pd.Series(float("nan"), index=df.index)
    event_kind.loc[pulse_buy] = 3.0
    event_kind.loc[absorption_buy] = 1.0
    event_kind.loc[release_buy] = 2.0
    technical_mode = event_kind.groupby(df["stock_code"], sort=False).ffill()
    sell = (
        ((technical_mode == 2) & release_sell)
        | ((technical_mode == 1) & absorption_sell)
        | ((technical_mode == 3) & pulse_sell)
    )
    release_rank = release["candidate_priority"].where(release_buy).groupby(df["trade_date"], sort=False).rank(pct=True)
    absorption_rank = (
        absorption["candidate_priority"].where(absorption_buy).groupby(df["trade_date"], sort=False).rank(pct=True)
    )
    pulse_rank = pulse["candidate_priority"].where(pulse_buy).groupby(df["trade_date"], sort=False).rank(pct=True)
    offsets = [(0, 2, 4), (0, 4, 2), (2, 0, 4), (2, 4, 0), (4, 0, 2), (4, 2, 0)][params["branch_order"]]
    out["candidate_priority"] = pd.DataFrame(
        {
            "pulse": pulse_rank + offsets[0],
            "absorption": absorption_rank + offsets[1],
            "release": release_rank + offsets[2],
        }
    ).max(axis=1)
    return (release_buy | absorption_buy | pulse_buy).fillna(False).astype(bool), sell.fillna(False).astype(bool), out


def _pulse_features(df, params):
    c, v = df["close"], df["volume"]
    codes = df["stock_code"]
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    day_return = c / _lag(c, codes) - 1
    historical_volatility = day_return.groupby(codes, sort=False).transform(
        lambda x: x.rolling(20, min_periods=20).std()
    )
    lagged_volatility = _lag(historical_volatility, codes)
    out["exit_volatility"] = lagged_volatility
    pulse = (day_return >= 0.08) & (day_return > 2.0 * lagged_volatility) & (day_return <= 0.205)
    pulse_close = c.where(pulse).groupby(codes, sort=False).ffill()
    pulse_volume = v.where(pulse).groupby(codes, sort=False).ffill()
    out["recent_pulse"] = (
        _lag(_high(pulse.astype(float), codes, [10, 10, 5][params["entry_variant"]]), codes).fillna(0).gt(0)
    )
    out["pulse_distance"] = c / _lag(pulse_close, codes) - 1
    out["pulse_volume_ratio"] = v / _lag(pulse_volume, codes).replace(0, float("nan"))
    out["day_return"] = day_return
    out["ma10"] = _mean(c, codes, 10)
    out["ma60"] = _mean(c, codes, 60)
    eligible = out["ma60"].notna() & (v > 0)
    above = (c > _mean(c, codes, 20)).astype(float).where(eligible)
    out["breadth"] = above.groupby(df["trade_date"], sort=False).transform("mean")
    return out


def _pulse_signals(df, params):
    out = df.copy(deep=False)
    buy = (
        out["recent_pulse"]
        & out["ma60"].notna()
        & (out["pulse_distance"] > [-0.05, 0.0, 0.0][params["entry_variant"]])
        & (out["pulse_distance"] < 0.08)
        & (out["pulse_volume_ratio"] < 0.60)
        & (out["day_return"] > 0)
        & (out["close"] > out["open"])
        & (out["breadth"] > params["breadth_min"])
        & (out["volume"] > 0)
    )
    sell = (out["close"] < out["ma10"] * (1.0 - params["stop_sigma"] * out["exit_volatility"])) | (
        out["day_return"] > params["take_sigma"] * out["exit_volatility"]
    )
    buy = buy & ~sell
    out["candidate_priority"] = (
        (out["pulse_distance"] - out["pulse_volume_ratio"] * 0.1)
        if params["rank_mode"] == 0
        else (out["pulse_distance"] / out["exit_volatility"].replace(0, float("nan")) - out["pulse_volume_ratio"])
    )
    return buy.fillna(False).astype(bool), sell.fillna(False).astype(bool), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(
            panel, lambda df: _compute_panel_features(df, {"entry_variant": 0}), strategy_meta=STRATEGY_META
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(
            panel,
            lambda df: _compute_panel_signals(
                df,
                {
                    "entry_variant": 0,
                    "branch_order": 0,
                    "take_sigma": 1.0,
                    "stop_sigma": 2.0,
                    "rank_mode": 1,
                    "breadth_min": 0.6,
                },
            ),
        )
