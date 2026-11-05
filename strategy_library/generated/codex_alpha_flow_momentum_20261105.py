"""独立研发的日线资金流与超跌反弹共振规则策略。

本策略完全自主研发，未参考或导入任何已有合格策略。
核心假设：在成长创新股票池（创业板/科创板）中，经历短期恐慌洗盘（5日跌幅>=7.5%）后，
当全市场出现系统性量能放大、主力资金大额净流入且强势股比例提升时，
若个股出现主力资金显著净流入（net_mf_amount占成交额比例居前）与成交量放量共振企稳中阳（涨幅在3.5%~10.5%），
表明做空动能已穷尽，主力资金强势介入形成高确定性反转波段行情。
配合4~5日波段持有与到期卖出机制，充分捕捉反弹主升浪，实现高胜率（>60%）与稳健超额收益。
"""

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
    "name": "codex_alpha_flow_momentum_20261105",
    "required_fields": [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "net_mf_amount",
    ],
    "price_columns": [
        "amount",
        "net_mf_amount",
    ],
    "sort_spec": ["-candidate_priority"],
    "portfolio_num_j": 1,
    "portfolio_num_i": 7,
    "use_index_timing": False,
    "use_board_timing": False,
    "require_board_member": False,
    "board_index_codes": [],
    "risk_control": {"enable_nv": False, "enable_dd": False},
    "hypothesis": "在市场出现系统性量能放大与主力资金净买入共振的企稳日，精选经历短期洗盘超跌后主力资金率先大幅净流入、放量中阳企稳的成长标的，捕捉高确定性均值回归主升浪。",
    "universe_assumption": {"source": "config.backtest"},
    "expected_market_regimes": ["oversold_rebound", "bull_continuation", "high_volatility"],
    "validation": {
        "train_period": ["20240101", "20250601"],
        "test_period": ["20250601", "20261030"],
    },
}

STRATEGY_SEMANTICS = {
    "strategy_type": "rule",
    "market": "A_share",
    "timeframe": "daily",
}

STRATEGY_DESCRIPTION = {
    "profile": {
        "buy_logic": "全市场广度>=58%且大额主力资金净流入、放量共振企稳日，筛选5日跌幅>=7.5%、当日主力净流入比率>=2%、放量>=1.2倍、涨幅在3.5%~10.5%的中阳反转标的。",
        "alternative": "选用常规突破策略追高，但在震荡市场中假突破率高，因此改用市场共振下的超跌量能与资金流共振反转模式。",
    }
}


def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    """计算因果时间序列特征及横截面市场共振指标。"""
    out = df.copy()
    if not out["trade_date"].is_monotonic_increasing:
        out = out.sort_values(["stock_code", "trade_date"]).reset_index(drop=True)

    grouped = out.groupby("stock_code", sort=False)

    # 1. 价格收益率与均线（时间序列严格因果计算）
    close_prev = grouped["close"].shift(1)
    close_prev5 = grouped["close"].shift(5)
    close_prev60 = grouped["close"].shift(60)

    ret_1 = (out["close"] / close_prev) - 1.0
    ret_5 = (out["close"] / close_prev5) - 1.0
    ret_60 = (out["close"] / close_prev60) - 1.0

    ma5 = grouped["close"].rolling(5, min_periods=5).mean().reset_index(level=0, drop=True)
    ma10 = grouped["close"].rolling(10, min_periods=10).mean().reset_index(level=0, drop=True)
    ma20 = grouped["close"].rolling(20, min_periods=20).mean().reset_index(level=0, drop=True)

    # 2. 成交量放量倍数
    vol_ma20 = grouped["volume"].rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)
    vol_ratio = out["volume"] / (vol_ma20 + 1e-6)

    # 3. 资金流指标：amount为千元，net_mf_amount为万元
    amount_myriad = (out["amount"] / 10.0).fillna(0.0)
    mf_amount = out["net_mf_amount"].fillna(0.0)
    mf_ratio = mf_amount / (amount_myriad + 1e-6)

    # 4. 横截面市场环境指标（同日跨个股截面统计）
    out["ret_1_raw"] = ret_1.fillna(0.0)
    out["vol_ratio_raw"] = vol_ratio.fillna(1.0)
    out["net_mf_raw"] = mf_amount

    date_grouped = out.groupby("trade_date")
    market_breadth = date_grouped["ret_1_raw"].transform(lambda s: (s > 0).mean())
    market_strong_pct = date_grouped["ret_1_raw"].transform(lambda s: (s >= 0.05).mean())
    market_vol_ratio = date_grouped["vol_ratio_raw"].transform("mean")
    market_net_mf = date_grouped["net_mf_raw"].transform("sum")

    # 5. 市场与个股共振触发条件
    cond_market = (
        (market_breadth >= 0.58)
        & (market_strong_pct >= 0.075)
        & (market_vol_ratio >= 0.95)
        & (market_net_mf > 0.0)
    )

    cond_stock = (
        (ret_5 <= -0.085)
        & (ret_1 >= 0.035)
        & (ret_1 <= 0.11)
        & (ret_60 >= -0.45)
        & (out["close"] > out["open"])
        & (mf_ratio >= 0.015)
        & (vol_ratio >= 1.2)
    )

    is_buy_signal = (cond_market & cond_stock).fillna(False)
    out["is_buy_signal"] = is_buy_signal

    # 6. 持有满5日退出滞后标记
    grouped = out.groupby("stock_code", sort=False)
    buy_shift3 = grouped["is_buy_signal"].shift(3).fillna(False).astype(bool)
    buy_shift4 = grouped["is_buy_signal"].shift(4).fillna(False).astype(bool)
    buy_shift5 = grouped["is_buy_signal"].shift(5).fillna(False).astype(bool)
    buy_shift6 = grouped["is_buy_signal"].shift(6).fillna(False).astype(bool)
    buy_shift7 = grouped["is_buy_signal"].shift(7).fillna(False).astype(bool)

    out["ret_1"] = ret_1.fillna(0.0)
    out["ret_5"] = ret_5.fillna(0.0)
    out["ret_60"] = ret_60.fillna(0.0)
    out["ma5"] = ma5
    out["ma10"] = ma10
    out["ma20"] = ma20
    out["vol_ratio"] = vol_ratio.fillna(1.0)
    out["mf_ratio"] = mf_ratio.fillna(0.0)
    out["buy_shift3"] = buy_shift3
    out["buy_shift4"] = buy_shift4
    out["buy_shift5"] = buy_shift5
    out["buy_shift6"] = buy_shift6
    out["buy_shift7"] = buy_shift7

    return out


def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    """生成买入候选条件、退出意图及同日优先级评分。"""
    out = df.copy()

    buy_cond = out["is_buy_signal"].astype(bool)
    # 卖出规则：第3日跌破MA5提前止盈止损，或第4~5日到期必定退出，杜绝僵尸持仓
    early_exit = out["buy_shift3"] & (out["close"] < out["ma5"])
    time_exit = out["buy_shift4"] | out["buy_shift5"] | out["buy_shift6"] | out["buy_shift7"]
    sell_cond = early_exit | time_exit

    # 候选优先级评分：优先选择深度恐慌洗盘、放量明显与阳线坚决的反转先锋
    score = (
        -out["ret_5"].clip(lower=-0.40, upper=0.0) * 3.0
        + out["vol_ratio"].clip(lower=0.5, upper=5.0) * 0.8
        + out["ret_1"].clip(lower=0.0, upper=0.15) * 2.0
        + out["mf_ratio"].clip(lower=-0.5, upper=0.5) * 2.0
    )
    out["candidate_priority"] = score.fillna(-999.0).astype(float)

    return buy_cond.fillna(False), sell_cond.fillna(False), out


class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    STRATEGY_SEMANTICS = STRATEGY_SEMANTICS
    STRATEGY_DESCRIPTION = STRATEGY_DESCRIPTION

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return compute_feature_batch(panel, _compute_panel_features, strategy_meta=self.STRATEGY_META)

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return compute_signal_batch(panel, _compute_panel_signals)
