"""Bollinger Bands factor template.

**因子假设**：
价格偏离布林带中轨的程度预示均值回归机会。
当价格接近下轨时（超卖），预期反弹；接近上轨时（超买），预期回调。

**适用场景**：
- 均值回归策略
- 震荡市场
- 短中期持仓（1-10日）

**自定义指南**：
- periods: 均值和标准差计算周期（默认20）
- num_std: 标准差倍数（默认2.0）
- direction: -1 表示买入下轨附近（均值回归）
"""
from __future__ import annotations

from factor_runtime import FactorDefinition, FactorEvaluationSpec
from quant_runtime.features import FeatureGraph
from quant_runtime.stores import BaseRef


def build_factor():
    """Build Bollinger Bands mean reversion factor."""
    graph = FeatureGraph()

    # Base data
    close = BaseRef("close")

    # Bollinger Bands parameters
    periods = 20
    num_std = 2.0

    # Middle Band (SMA)
    middle_band = graph.add(
        "rolling_mean",
        (close,),
        output_name="middle_band",
        node_id="middle_band",
        params={"window": periods},
        lookback=periods,
        warmup=periods,
    )

    # Standard Deviation
    rolling_std = graph.add(
        "rolling_std",
        (close,),
        output_name="rolling_std",
        node_id="rolling_std",
        params={"window": periods},
        lookback=periods,
        warmup=periods,
    )

    # Upper Band = Middle + num_std * Std
    std_times_mult = graph.add(
        "multiply_scalar",
        (rolling_std,),
        output_name="std_times_mult",
        node_id="std_times_mult",
        params={"scalar": num_std},
        lookback=0,
        warmup=0,
    )

    upper_band = graph.add(
        "add",
        (middle_band, std_times_mult),
        output_name="upper_band",
        node_id="upper_band",
        params={},
        lookback=0,
        warmup=0,
    )

    # Lower Band = Middle - num_std * Std
    lower_band = graph.add(
        "subtract",
        (middle_band, std_times_mult),
        output_name="lower_band",
        node_id="lower_band",
        params={},
        lookback=0,
        warmup=0,
    )

    # Band Width = Upper - Lower
    band_width = graph.add(
        "subtract",
        (upper_band, lower_band),
        output_name="band_width",
        node_id="band_width",
        params={},
        lookback=0,
        warmup=0,
    )

    # Percent B = (Close - Lower) / Band Width
    # Values: 0 = at lower band, 0.5 = at middle, 1.0 = at upper band
    close_minus_lower = graph.add(
        "subtract",
        (close, lower_band),
        output_name="close_minus_lower",
        node_id="close_minus_lower",
        params={},
        lookback=0,
        warmup=0,
    )

    percent_b = graph.add(
        "divide_safe",
        (close_minus_lower, band_width),
        output_name="percent_b",
        node_id="percent_b",
        params={"fill_value": 0.5},
        lookback=0,
        warmup=0,
    )

    # Factor value: Distance from middle (for mean reversion)
    # Subtract 0.5 to center at 0, then negate
    # Lower band (percent_b near 0) -> positive factor value
    centered_percent_b = graph.add(
        "subtract_scalar",
        (percent_b,),
        output_name="centered_percent_b",
        node_id="centered_percent_b",
        params={"scalar": 0.5},
        lookback=0,
        warmup=0,
    )

    # Keep %B centered and let direction=-1 select the lower band.
    factor_value = graph.add(
        "identity",
        (centered_percent_b,),
        output_name="factor_value",
        node_id="factor_value",
        params={},
        lookback=0,
        warmup=0,
    )

    definition = FactorDefinition(
        name="bollinger_template",
        primary=factor_value,
        evaluation=FactorEvaluationSpec(
            horizons=(1, 5, 10),
            quantiles=5,
            minimum_breadth=5,
        ),
        family="technical",
        title="Bollinger Bands Mean Reversion",
        hypothesis=(
            f"布林带({periods}日, {num_std}σ)偏离度预示均值回归。"
            "价格接近下轨时（%B 接近 0），预期反弹回中轨；"
            "接近上轨时（%B 接近 1），预期回调。"
            "因子值 = -((%B - 0.5))，即买入下轨附近股票。"
        ),
        feature=f"bollinger_percent_b({periods},{num_std}).mean_reversion",
        universe_mode="static_snapshot",
        universe_label="静态股票快照",
        read_lookback=periods,
        label_tail=20,
        observation_time="close",
        decision_time="next_open",
        label_price="close",
        direction=-1,  # Buy at lower band
        qualification_comparison="strict",
        qualification_thresholds={
            "min_mean_rank_ic": 0.02,
            "min_rank_ic_ir": 0.5,
            "min_coverage": 0.8,
        },
        preprocessing=("winsorize",),
    )

    return graph, definition


FACTOR_FACTORY = build_factor
