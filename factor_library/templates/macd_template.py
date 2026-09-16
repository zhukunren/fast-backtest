"""MACD (Moving Average Convergence Divergence) factor template.

**因子假设**：
MACD 指标通过快慢均线的差值捕捉趋势变化。
正的 MACD 值表示上升趋势，负值表示下降趋势。

**适用场景**：
- 趋势跟踪策略
- 中期持仓（5-20日）
- 趋势市场

**自定义指南**：
- fast_period: 快速EMA周期（默认12）
- slow_period: 慢速EMA周期（默认26）
- signal_period: 信号线周期（默认9）
- direction: 1 表示跟随趋势
"""
from __future__ import annotations

from factor_runtime import FactorDefinition, FactorEvaluationSpec
from quant_runtime.features import FeatureGraph
from quant_runtime.stores import BaseRef


FACTOR_PERIODS = 26  # Slow EMA span.


def build_factor():
    """Build MACD trend following factor."""
    graph = FeatureGraph()

    # Base data
    close = BaseRef("close")

    # MACD parameters
    fast_period = 12
    slow_period = FACTOR_PERIODS
    signal_period = 9

    # Fast EMA (use rolling mean as approximation)
    fast_ema = graph.add(
        "ewm_mean",
        (close,),
        output_name="fast_ema",
        node_id="fast_ema",
        params={"span": fast_period, "adjust": False},
        lookback=fast_period * 2,
        warmup=fast_period * 2,
    )

    # Slow EMA
    slow_ema = graph.add(
        "ewm_mean",
        (close,),
        output_name="slow_ema",
        node_id="slow_ema",
        params={"span": slow_period, "adjust": False},
        lookback=slow_period * 2,
        warmup=slow_period * 2,
    )

    # MACD Line = Fast EMA - Slow EMA
    macd_line = graph.add(
        "subtract",
        (fast_ema, slow_ema),
        output_name="macd_line",
        node_id="macd_line",
        params={},
        lookback=0,
        warmup=0,
    )

    # Signal Line = EMA of MACD Line
    signal_line = graph.add(
        "ewm_mean",
        (macd_line,),
        output_name="signal_line",
        node_id="signal_line",
        params={"span": signal_period, "adjust": False},
        lookback=signal_period * 2,
        warmup=signal_period * 2,
    )

    # MACD Histogram = MACD Line - Signal Line
    macd_histogram = graph.add(
        "subtract",
        (macd_line, signal_line),
        output_name="macd_histogram",
        node_id="macd_histogram",
        params={},
        lookback=0,
        warmup=0,
    )

    # Use MACD histogram as factor value
    # Positive histogram = bullish signal
    factor_value = graph.add(
        "identity",
        (macd_histogram,),
        output_name="factor_value",
        node_id="factor_value",
        params={},
        lookback=0,
        warmup=0,
    )

    total_lookback = max(fast_period, slow_period) * 2 + signal_period * 2

    definition = FactorDefinition(
        name="macd_template",
        primary=factor_value,
        evaluation=FactorEvaluationSpec(
            horizons=(1, 5, 10, 20),
            quantiles=5,
            minimum_breadth=5,
        ),
        family="technical",
        title="MACD Trend Following",
        hypothesis=(
            f"MACD({fast_period},{slow_period},{signal_period}) 柱状图捕捉趋势动量。"
            "正的柱状图值表示快线在信号线上方，预示上升趋势；"
            "负值表示下降趋势。因子方向为 1，即买入正柱状图股票。"
        ),
        feature=f"macd_histogram({fast_period},{slow_period},{signal_period})",
        universe_mode="static_snapshot",
        universe_label="静态股票快照",
        read_lookback=total_lookback,
        label_tail=20,
        observation_time="close",
        decision_time="next_open",
        label_price="close",
        direction=1,  # Buy positive MACD histogram
        qualification_comparison="strict",
        qualification_thresholds={
            "min_mean_rank_ic": 0.02,
            "min_rank_ic_ir": 0.5,
            "min_coverage": 0.8,
        },
        preprocessing=("winsorize", "zscore"),  # Normalize across stocks
    )

    return graph, definition


FACTOR_FACTORY = build_factor
