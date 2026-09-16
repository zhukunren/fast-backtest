"""RSI (Relative Strength Index) factor template.

**因子假设**：
当 RSI 指标显示超卖（低于30）时，股票存在均值回归机会。
RSI 衡量价格变动的速度和幅度，极端值通常预示着反转。

**适用场景**：
- 均值回归策略
- 短期交易（1-5日持仓）
- 震荡市场

**自定义指南**：
- periods: RSI 周期（默认14，常用6/14/24）
- oversold_threshold: 超卖阈值（默认30）
- overbought_threshold: 超买阈值（默认70）
- direction: -1 表示买入超卖，1 表示买入超买
"""
from __future__ import annotations

from factor_runtime import FactorDefinition, FactorEvaluationSpec
from quant_runtime.features import FeatureGraph
from quant_runtime.stores import BaseRef


FACTOR_PERIODS = 14


def build_factor():
    """Build RSI mean reversion factor."""
    graph = FeatureGraph()

    # Base data
    close = BaseRef("close")

    # Calculate price changes
    delta = graph.add(
        "diff",
        (close,),
        output_name="price_delta",
        node_id="delta",
        params={"periods": 1},
        lookback=1,
        warmup=1,
    )

    # Separate gains and losses
    gains = graph.add(
        "clip",
        (delta,),
        output_name="gains",
        node_id="gains",
        params={"a_min": 0, "a_max": None},
        lookback=0,
        warmup=0,
    )

    losses = graph.add(
        "clip",
        (delta,),
        output_name="losses_neg",
        node_id="losses_neg",
        params={"a_min": None, "a_max": 0},
        lookback=0,
        warmup=0,
    )

    # Absolute losses
    losses_abs = graph.add(
        "abs",
        (losses,),
        output_name="losses",
        node_id="losses",
        params={},
        lookback=0,
        warmup=0,
    )

    # Average gains and losses (EMA-like using rolling mean)
    periods = FACTOR_PERIODS
    avg_gains = graph.add(
        "rolling_mean",
        (gains,),
        output_name="avg_gains",
        node_id="avg_gains",
        params={"window": periods},
        lookback=periods,
        warmup=periods,
    )

    avg_losses = graph.add(
        "rolling_mean",
        (losses_abs,),
        output_name="avg_losses",
        node_id="avg_losses",
        params={"window": periods},
        lookback=periods,
        warmup=periods,
    )

    # RSI = 100 * gains / (gains + losses); a flat window is neutral (50).
    total_change = graph.add(
        "add",
        (avg_gains, avg_losses),
        output_name="total_change",
        node_id="total_change",
        params={},
        lookback=0,
        warmup=0,
    )

    gain_share = graph.add(
        "divide_safe",
        (avg_gains, total_change),
        output_name="gain_share",
        node_id="gain_share",
        params={"fill_value": 0.5},
        lookback=0,
        warmup=0,
    )

    # divide_safe also fills missing inputs; restore NaN for unobserved windows.
    observed_zero = graph.add(
        "multiply_scalar",
        (total_change,),
        output_name="observed_zero",
        node_id="observed_zero",
        params={"scalar": 0.0},
        lookback=0,
        warmup=0,
    )

    observed_gain_share = graph.add(
        "add",
        (gain_share, observed_zero),
        output_name="observed_gain_share",
        node_id="observed_gain_share",
        params={},
        lookback=0,
        warmup=0,
    )

    rsi = graph.add(
        "multiply_scalar",
        (observed_gain_share,),
        output_name="rsi",
        node_id="rsi",
        params={"scalar": 100.0},
        lookback=0,
        warmup=0,
    )

    # Keep raw RSI and let FactorDefinition.direction=-1 select low RSI.
    factor_value = graph.add(
        "identity",
        (rsi,),
        output_name="factor_value",
        node_id="factor_value",
        params={},
        lookback=0,
        warmup=0,
    )

    definition = FactorDefinition(
        name="rsi_template",
        primary=factor_value,
        evaluation=FactorEvaluationSpec(
            horizons=(1, 5, 10),
            quantiles=5,
            minimum_breadth=5,
        ),
        family="technical",
        title="RSI Mean Reversion",
        hypothesis=(
            f"RSI({periods}) 超卖水平预示均值回归机会。"
            "当 RSI < 30 时，股票通常会反弹；当 RSI > 70 时，股票可能回调。"
            "因子方向为 -1，即买入低 RSI（高因子值）股票。"
        ),
        feature=f"rsi({periods}).negative_for_mean_reversion",
        universe_mode="static_snapshot",
        universe_label="静态股票快照",
        read_lookback=periods + 1,
        label_tail=20,
        observation_time="close",
        decision_time="next_open",
        label_price="close",
        direction=-1,  # Buy oversold (low RSI = high factor value)
        qualification_comparison="strict",
        qualification_thresholds={
            "min_mean_rank_ic": 0.02,
            "min_rank_ic_ir": 0.5,
            "min_coverage": 0.8,
        },
        preprocessing=("winsorize",),  # Handle outliers
    )

    return graph, definition


FACTOR_FACTORY = build_factor
