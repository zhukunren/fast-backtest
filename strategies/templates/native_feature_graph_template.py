"""REFERENCE_ONLY: a small, runnable native FeatureGraph strategy.

Use this profile when the feature stage is stock-local and the panel is large
enough for native array execution and wave scheduling to amortize setup cost.
Built-in Numba kernels persist compiled code between processes, but the first
call in a fresh process can still pay compilation cost. The runtime owns
partitioning, barriers, merging, signal finalization, and portfolio state.
Authors should not add a thread pool or split a DataFrame themselves.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    FeatureGraph,
    PanelView,
    SignalBatch,
    StandardStockKernel,
)


STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "native_feature_graph_reference",
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 1,
    "use_market_features": False,
    "market_rank_specs": [],
    "market_aggregate_specs": [],
    "market_feature_passthrough_cols": [],
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share",
    "timeframe": "daily",
    "style": "native_stock_graph_reference",
}
STRATEGY_DESCRIPTION = {
    "entry": "Buys a positive twenty-day momentum candidate above its moving average.",
    "exit": "Exits when momentum turns negative.",
    "ranking": "Ranks candidates by the finite twenty-day return.",
}
STRATEGY_LIMITS: dict[str, int] = {}


# Graph nodes are pure stock-local operations.  A date rank or breadth node
# must be a separate date-scoped node and must not be placed in this wave.
FEATURE_GRAPH = FeatureGraph()
FEATURE_GRAPH.add(
    node_id="native_ret_20",
    outputs=("ret_20",),
    inputs=("close",),
    kernel=StandardStockKernel(
        operation="pct_change",
        input_names=("close",),
        output_name="ret_20",
        periods=20,
        kernel_id="reference_ret_20",
    ),
    scope="stock",
    lookback=20,
    warmup=20,
    parallel_safe=True,
    backend="native",
)
FEATURE_GRAPH.add(
    node_id="native_ma_20",
    outputs=("ma_20",),
    inputs=("close",),
    kernel=StandardStockKernel(
        operation="rolling_mean",
        input_names=("close",),
        output_name="ma_20",
        window=20,
        kernel_id="reference_ma_20",
    ),
    scope="stock",
    lookback=20,
    warmup=20,
    parallel_safe=True,
    backend="native",
)


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    """Pandas oracle used by direct authoring fixtures and non-graph callers."""
    out = df.copy()
    grouped = out.groupby("stock_code", sort=False)
    out["ret_20"] = grouped["close"].pct_change(20)
    out["ma_20"] = grouped["close"].transform(
        lambda values: values.rolling(20, min_periods=20).mean()
    )
    return out.loc[:, ["trade_date", "stock_code", "ret_20", "ma_20"]]


def _compute_panel_signals(panel: PanelView) -> SignalBatch:
    ret_20 = np.asarray(panel.column("ret_20"), dtype=np.float64)
    ma_20 = np.asarray(panel.column("ma_20"), dtype=np.float64)
    close = np.asarray(panel.column("close"), dtype=np.float64)
    buy = (ret_20 > 0.10) & (close > ma_20)
    sell = (ret_20 < 0.0)
    priority = np.where(np.isfinite(ret_20), ret_20, -1.0e9)
    return SignalBatch(
        buy_raw=np.asarray(buy, dtype=bool),
        sell_raw=np.asarray(sell, dtype=bool),
        columns={"candidate_priority": priority},
    )


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    FEATURE_GRAPH = FEATURE_GRAPH
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        from strategies.api import compute_feature_batch

        return compute_feature_batch(
            panel,
            _compute_panel_features,
            strategy_meta=self.STRATEGY_META,
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return _compute_panel_signals(panel)


__all__ = ["FEATURE_GRAPH", "STRATEGY_META", "Strategy"]
