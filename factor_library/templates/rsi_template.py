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
    periods = 14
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

    # Relative Strength (RS)
    rs = graph.add(
        "divide_safe",
        (avg_gains, avg_losses),
        output_name="rs",
        node_id="rs",
        params={"fill_value": 1.0},
        lookback=0,
        warmup=0,
    )

    # RSI = 100 - (100 / (1 + RS))
    one_plus_rs = graph.add(
        "add_scalar",
        (rs,),
        output_name="one_plus_rs",
        node_id="one_plus_rs",
        params={"scalar": 1.0},
        lookback=0,
        warmup=0,
    )

    rsi_raw = graph.add(
        "divide_scalar",
        (one_plus_rs,),
        output_name="rsi_intermediate",
        node_id="rsi_intermediate",
        params={"scalar": 100.0},
        lookback=0,
        warmup=0,
    )

    rsi = graph.add(
        "subtract_from_scalar",
        (rsi_raw,),
        output_name="rsi",
        node_id="rsi",
        params={"scalar": 100.0},
        lookback=0,
        warmup=0,
    )

    # Factor value: Negative RSI for mean reversion (buy oversold)
    # Lower RSI (oversold) -> higher factor value after negation
    factor_value = graph.add(
        "multiply_scalar",
        (rsi,),
        output_name="factor_value",
        node_id="factor_value",
        params={"scalar": -1.0},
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
            "mean_ic": 0.02,
            "ic_ir": 0.5,
            "coverage": 0.8,
        },
        preprocessing=("winsorize",),  # Handle outliers
    )

    return graph, definition


FACTOR_FACTORY = build_factor
