"""Reviewed strategy examples that may be sent to an external authoring agent."""

from __future__ import annotations

from textwrap import dedent


def panel_example(request: dict) -> str:
    """Return a neutral, executable example using only the public author API."""
    dynamic = request.get("portfolio_engine") == "target_weight"
    meta = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
        "feature_scope": "stock",
        "name": "daily_strategy",
        "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume"],
        "risk_control": {"enable_nv": False, "enable_dd": False},
    }
    if dynamic:
        meta["portfolio_construction"] = {
            "mode": "target_weight",
            "allocation_method": "equal_weight",
            "eligibility_col": "eligible",
            "target_exposure": request["target_exposure"],
            "max_positions": request["max_positions"],
            "rebalance_frequency": request["rebalance_frequency"],
            "decision_timing": "close",
            "execution_timing": "next_open",
            "retry_policy": "next_session",
        }
    else:
        meta.update(
            sort_spec=["-score"], portfolio_num_j=request["portfolio_num_j"], portfolio_num_i=request["portfolio_num_i"]
        )
    output = "eligible" if dynamic else "score"
    dtype = "bool" if dynamic else "float64"
    source = (
        "import numpy as np\n"
        "from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, build_shared_panel_feature_graph\n\n"
        "# Empty outputs are interface placeholders; choose formulas and capabilities from the hypothesis.\n"
        "# Custom cross-sections: choose feature_scope='cross_section', implement compute_features,\n"
        "# and declare all graph inputs/outputs below; the six built-in transforms are optional conveniences.\n"
        f"STRATEGY_META = {meta!r}\n\n"
        "class Strategy(BaseStrategy):\n"
        "    STRATEGY_META = STRATEGY_META\n\n"
        "    def compute_features(self, panel: PanelView) -> FeatureBatch:\n"
        f"        return FeatureBatch(columns={{{output!r}: np.zeros(panel.row_count, dtype={dtype!r})}})\n"
    )
    if not dynamic:
        source += (
            "\n    def compute_signals(self, panel: PanelView) -> SignalBatch:\n"
            "        return SignalBatch(buy_raw=np.zeros(panel.row_count, dtype=bool),\n"
            "                           sell_raw=np.zeros(panel.row_count, dtype=bool), columns={})\n"
        )
    source += (
        "\nStrategy.FEATURE_GRAPH = build_shared_panel_feature_graph(\n"
        "    Strategy, graph_id='daily_strategy', input_names=('close', 'volume'),\n"
        f"    output_names=({output!r},), output_dtypes={{{output!r}: {dtype!r}}},\n"
        ")\n"
    )
    return source


def single_example() -> str:
    return dedent("""\
        import pandas as pd
        from strategies.api import BaseStrategy, finalize_signals

        STRATEGY_META = {"strategy_contract_version": "2.0", "execution_mode": "single",
                         "sort_spec": ["-score"], "portfolio_num_j": 1, "portfolio_num_i": 1}

        # Empty signals are interface placeholders, not a strategy recommendation.
        class Strategy(BaseStrategy):
            STRATEGY_META = STRATEGY_META

            def build_single_signals(self, df):
                # Preserve keys, row order and OHLCV. Sort before time-series operations.
                out = df.copy()
                out["score"] = 0.0
                buy_cond = pd.Series(False, index=out.index, dtype=bool)
                sell_cond = pd.Series(False, index=out.index, dtype=bool)
                return finalize_signals(out, buy_cond, sell_cond)
        """)
