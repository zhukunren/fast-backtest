"""Minimal rank/breadth injection fixture; not a production strategy."""

import numpy as np

from strategies.api import BaseStrategy, compute_feature_batch, compute_signal_batch

MARKET_FEATURE_SOURCE_COLUMNS = (
    "mf_growth_is_up",
    "mf_growth_is_strong",
    "mf_growth_is_limit_like",
    "mf_growth_ret_5",
    "mf_growth_ret_20",
)
STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "sort_spec": ["-score"],
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "cross_section_specs": [
        {
            "source_col": f"{name}_score_xs",
            "output_col": f"{name}_rank",
            "pct_col": f"{name}_pct_rank",
            "count_col": f"{name}_rank_count",
            "method": "rank",
            "rank_method": "ordinal",
            "ascending": False,
            "sample": {"finite_only": False, "group_missing": "keep"},
        }
        for name in ("pbqr", "burst")
    ]
    + [
        {
            "source_col": source,
            "output_col": output,
            "method": method,
            "sample": {"finite_only": False, "group_missing": "keep"},
        }
        for source, output, method in zip(
            MARKET_FEATURE_SOURCE_COLUMNS,
            ("pos_ratio", "strong_ratio", "limit_ratio", "median_ret_5", "median_ret_20"),
            ("mean", "mean", "mean", "median", "median"),
            strict=True,
        )
    ],
}


def _features(frame):
    out = frame.sort_values(["stock_code", "trade_date"], kind="mergesort").copy()
    grouped = out.groupby("stock_code", sort=False)["close"]
    daily, short, medium = (out["close"] / grouped.shift(n) - 1.0 for n in (1, 5, 20))
    growth = out["stock_code"].str.startswith(("300", "301", "688"))
    for name, threshold in zip(MARKET_FEATURE_SOURCE_COLUMNS[:3], (0.0, 0.05, 0.095), strict=True):
        out[name] = np.where(growth, (daily > threshold).astype(float), np.nan)
    out["mf_growth_ret_5"], out["mf_growth_ret_20"] = short.where(growth), medium.where(growth)
    out["pbqr_score_xs"], out["burst_score_xs"] = short.fillna(0.0), medium.fillna(0.0)
    return out


def _compute_panel_signals(frame):
    out = frame.copy()
    regime = (
        out["pos_ratio"].clip(0.0, 1.0)
        + 2.2 * out["strong_ratio"].clip(0.0, 0.25)
        + 4.0 * out["limit_ratio"].clip(0.0, 0.12)
        + 4.0 * out["median_ret_5"].clip(-0.08, 0.12)
        + 2.0 * out["median_ret_20"].clip(-0.15, 0.25)
    ).fillna(0.0)
    out["score"] = np.maximum(out["pbqr_score_xs"] + 0.40 * regime, out["burst_score_xs"] + 0.55 * regime + 1.0)
    out["score"] = np.nan_to_num(out["score"], nan=-1e9, posinf=-1e9, neginf=-1e9)
    return (out["pbqr_rank"] <= 2) & (out["score"] > 0), out["score"] < 0, out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def compute_features(self, panel):
        return compute_feature_batch(panel, _features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel):
        return compute_signal_batch(panel, _compute_panel_signals)
