import numpy as np
import pandas as pd

from strategies.api import BaseStrategy, FeatureBatch, PanelView, SignalBatch, build_shared_panel_feature_graph

STRATEGY_META = {
    "strategy_contract_version": "2.0",
    "execution_mode": "panel",
    "feature_scope": "stock",
    "name": "trend_consolidation_breakout_v1",
    "hypothesis": "科技成长股在中期上升趋势中整理后，温和放量突破可能反映持续需求；过滤高波动与弱趋势突破，趋势失效时退出。",
    "required_fields": ["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
    "price_columns": ["amount"],
    "sort_spec": ["-score"],
    "portfolio_num_j": 3,
    "portfolio_num_i": 2,
    "risk_control": {
        "enable_nv": False,
        "enable_dd": True,
        "warn_dd": -0.10,
        "danger_dd": -0.16,
        "lock_dd": -0.21,
        "dd_ratios": [1.0, 0.65, 0.35, 0.15],
    },
}

FEATURE_NAMES = ("score", "trend_entry", "trend_exit")


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        names = ("trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount")
        frame = pd.DataFrame({name: np.asarray(panel.column(name)) for name in names})
        frame["_row"] = np.arange(panel.row_count)
        frame = frame.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
        groups = frame["stock_code"]
        c = pd.to_numeric(frame["close"], errors="coerce")
        h = pd.to_numeric(frame["high"], errors="coerce")
        low = pd.to_numeric(frame["low"], errors="coerce")
        v = pd.to_numeric(frame["volume"], errors="coerce")
        a = pd.to_numeric(frame["amount"], errors="coerce")

        def lag(x, n=1):
            return x.groupby(groups, sort=False).shift(n)

        def rolling(x, n, operation):
            return x.groupby(groups, sort=False).transform(lambda s: getattr(s.rolling(n, min_periods=n), operation)())

        ma10 = rolling(c, 10, "mean")
        ma20 = rolling(c, 20, "mean")
        ma60 = rolling(c, 60, "mean")
        prior_high = lag(rolling(h, 20, "max"))
        prior_low = lag(rolling(low, 20, "min"))
        peak20 = rolling(h, 20, "max")
        volume_base = lag(rolling(v, 20, "mean"))
        amount_base = lag(rolling(a, 20, "mean"))
        previous = lag(c)
        tr = pd.concat([h - low, (h - previous).abs(), (low - previous).abs()], axis=1).max(axis=1)
        atr = rolling(tr, 14, "mean")
        atr_ratio = atr / c.where(c > 0)
        volume_ratio = v / volume_base.where(volume_base > 0)
        close60 = lag(c, 60)
        momentum = c / close60.where(close60 > 0) - 1.0
        daily_return = c / previous.where(previous > 0) - 1.0
        consolidation = prior_high / prior_low.where(prior_low > 0) - 1.0
        close_location = (c - low) / (h - low).where(h > low)
        valid = (c > 0) & (low > 0) & (h >= c) & (low <= c) & (v > 0)
        entry = (
            valid
            & (c > prior_high)
            & (c <= prior_high * 1.035)
            & (ma10 > ma20)
            & (ma20 > ma60)
            & (ma20 > lag(ma20, 5))
            & (ma60 > lag(ma60, 10))
            & (previous >= lag(ma20))
            & (momentum > 0.12)
            & (momentum < 0.55)
            & (consolidation < 0.24)
            & (volume_ratio >= 1.20)
            & (volume_ratio <= 2.8)
            & (atr_ratio >= 0.012)
            & (atr_ratio <= 0.040)
            & (daily_return > 0)
            & (daily_return < 0.075)
            & (close_location >= 0.70)
            & (c <= ma20 * 1.12)
            & (amount_base >= 200000.0)
        )
        exit_signal = valid & ((c < ma20) | (c < peak20 - 2.5 * atr) | (daily_return <= -0.065))
        raw_score = momentum.clip(-1, 2) - 4.0 * atr_ratio - 0.5 * consolidation + 0.02 * volume_ratio.clip(0, 2.8)
        score = raw_score.replace([np.inf, -np.inf], np.nan).fillna(-100.0)
        restore = np.argsort(frame["_row"].to_numpy(), kind="stable")
        return FeatureBatch(
            columns={
                "score": score.to_numpy(dtype="float64")[restore],
                "trend_entry": entry.fillna(False).to_numpy(dtype="float64")[restore],
                "trend_exit": exit_signal.fillna(False).to_numpy(dtype="float64")[restore],
            }
        )

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        entry = np.asarray(panel.column("trend_entry")) > 0.5
        exit_signal = np.asarray(panel.column("trend_exit")) > 0.5
        return SignalBatch(buy_raw=entry & ~exit_signal, sell_raw=exit_signal, columns={})


Strategy.FEATURE_GRAPH = build_shared_panel_feature_graph(
    Strategy,
    graph_id="trend_consolidation_breakout_v1",
    input_names=("trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"),
    output_names=FEATURE_NAMES,
    output_dtypes={name: "float64" for name in FEATURE_NAMES},
)

STRATEGY_SEMANTICS = {
    "decision": "截至当日收盘的个股历史生成原始信号；成交、交易限制与费用由固定引擎处理。",
    "entry": "中期上升趋势、有限整理及温和放量的20日高点突破，过滤高波动和偏离均线过远的股票。",
    "exit": "跌破MA20、从20日最高价回落超过2.5倍ATR14或单日下跌至少6.5%。",
    "ranking": "60日动量减历史波动与整理幅度惩罚，加入有限量比确认。",
    "risk": "引擎依据组合回撤缩放新开仓，不强制调整已有持仓。",
}
STRATEGY_DESCRIPTION = (
    "同一趋势整理突破策略第二轮；提高突破质量、提前价格退出并启用引擎新仓回撤缩放；固定slot_broker、curve、3x2槽位。"
)
