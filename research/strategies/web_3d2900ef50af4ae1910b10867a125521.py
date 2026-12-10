"""Self-contained causal daily momentum strategy for the V1 panel signal path."""

from __future__ import annotations

import numpy as np

from strategies.api import (
    BaseStrategy,
    FeatureBatch,
    PanelView,
    SharedBaseRef,
    SharedFeatureGraph,
    SharedFeatureNodeSpec,
    SharedFeatureRef,
    SignalBatch,
    compute_feature_batch,
)

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "daily_multihorizon_momentum",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "cross_section_specs": [],
}

FEATURE_GRAPH = SharedFeatureGraph()
for _period in (20, 60, 120):
    _name = f"momentum_{_period}"
    FEATURE_GRAPH.add_node(
        SharedFeatureNodeSpec(
            node_id=f"stock_{_name}",
            operation_id="pct_change",
            inputs=(SharedBaseRef("close"),),
            output=SharedFeatureRef(_name, node_id=f"stock_{_name}"),
            params={"periods": _period},
            required_raw_fields=("close",),
            scope="stock",
            lookback=_period,
            deterministic=True,
        )
    )

STRATEGY_SEMANTICS = {
    "strategy_type": "multi_period_momentum",
    "holding_period": "medium",
    "market": "A_share",
    "timeframe": "daily",
    "primary_signals": ["price_momentum"],
    "risk_profile": "trend_following",
}

STRATEGY_DESCRIPTION = {
    "entry": "Buy candidates require positive 20-, 60-, and 120-day returns, with 60-day momentum above 5% and 120-day momentum above 12%.",
    "exit": "Exit intent is generated when 20-day momentum falls below -3% or 60-day momentum turns negative.",
    "ranking": "candidate_priority combines 20-, 60-, and 120-day returns with weights 0.20, 0.35, and 0.45.",
    "risk": "The strategy does not maintain portfolio state; slot_broker owns slots, execution, costs, holdings, and NAV.",
}
STRATEGY_LIMITS: dict[str, int] = {}


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    FEATURE_GRAPH = FEATURE_GRAPH
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION
    STRATEGY_LIMITS = STRATEGY_LIMITS

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        def build(frame):
            out = frame.loc[:, ["stock_code", "trade_date"]].copy()
            grouped = frame.groupby("stock_code", sort=False)["close"]
            for period in (20, 60, 120):
                out[f"momentum_{period}"] = grouped.pct_change(period)
            return out

        return compute_feature_batch(panel, build, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        momentum_20 = np.asarray(panel.column("momentum_20"), dtype=float)
        momentum_60 = np.asarray(panel.column("momentum_60"), dtype=float)
        momentum_120 = np.asarray(panel.column("momentum_120"), dtype=float)

        finite = np.isfinite(momentum_20) & np.isfinite(momentum_60) & np.isfinite(momentum_120)
        buy_raw = finite & (momentum_20 > 0.0) & (momentum_60 > 0.05) & (momentum_120 > 0.12)
        sell_raw = finite & ((momentum_20 < -0.03) | (momentum_60 < 0.0))

        score = 0.20 * momentum_20 + 0.35 * momentum_60 + 0.45 * momentum_120
        priority = np.where(np.isfinite(score), score, -1.0e12).astype(float, copy=False)
        return SignalBatch(
            buy_raw=buy_raw.astype(bool, copy=False),
            sell_raw=sell_raw.astype(bool, copy=False),
            columns={"candidate_priority": priority},
        )
