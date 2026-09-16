"""Event-driven factor template.

**因子假设**：
特定事件发生后，结合短期动量信号，可以预测未来收益。
事件标记股票进入关注池，动量确认方向。

**适用场景**：
- 事件驱动策略
- 基本面事件 + 技术确认
- 中短期持仓（1-10日）

**自定义指南**：
- 修改 event_signal 的定义以匹配实际事件
- 调整 momentum_periods 改变动量确认窗口
- direction: 1 表示事件+正动量，-1 表示事件+负动量

**事件示例**：
- 成交量突破（现实现）
- 跳空突破
- 新高/新低
- 财报发布日
- 分析师评级变化
"""
from __future__ import annotations

from factor_runtime import FactorDefinition, FactorEvaluationSpec
from quant_runtime.features import FeatureGraph
from quant_runtime.stores import BaseRef


FACTOR_PERIODS = 5  # Momentum confirmation window.


def build_factor():
    """Build event-driven factor with momentum confirmation."""
    graph = FeatureGraph()

    # Base data
    close = BaseRef("close")
    volume = BaseRef("volume")

    # Event signal: Volume spike (example event)
    # Calculate 20-day average volume
    avg_volume = graph.add(
        "rolling_mean",
        (volume,),
        output_name="avg_volume",
        node_id="avg_volume",
        params={"window": 20},
        lookback=20,
        warmup=20,
    )

    # Volume ratio
    volume_ratio = graph.add(
        "divide_safe",
        (volume, avg_volume),
        output_name="volume_ratio",
        node_id="volume_ratio",
        params={"fill_value": 1.0},
        lookback=0,
        warmup=0,
    )

    # Event flag: Volume > 2x average (you can customize this threshold)
    event_threshold = 2.0
    event_signal = graph.add(
        "greater_than_scalar",
        (volume_ratio,),
        output_name="event_signal",
        node_id="event_signal",
        params={"threshold": event_threshold},
        lookback=0,
        warmup=0,
    )

    # Momentum confirmation: Short-term price momentum
    momentum_periods = FACTOR_PERIODS
    momentum = graph.add(
        "pct_change",
        (close,),
        output_name="momentum",
        node_id="momentum",
        params={"periods": momentum_periods},
        lookback=momentum_periods,
        warmup=momentum_periods,
    )

    # Combine event signal with momentum
    # Factor = event_flag * momentum
    # Only active when event occurs AND momentum confirms direction
    event_signal_float = graph.add(
        "cast_to_float",
        (event_signal,),
        output_name="event_signal_float",
        node_id="event_signal_float",
        params={},
        lookback=0,
        warmup=0,
    )

    factor_value = graph.add(
        "multiply",
        (event_signal_float, momentum),
        output_name="factor_value",
        node_id="factor_value",
        params={},
        lookback=0,
        warmup=0,
    )

    total_lookback = max(20, momentum_periods)

    definition = FactorDefinition(
        name="event_driven_template",
        primary=factor_value,
        evaluation=FactorEvaluationSpec(
            horizons=(1, 5, 10),
            quantiles=5,
            minimum_breadth=5,
        ),
        family="event",
        title="Event-Driven with Momentum Confirmation",
        hypothesis=(
            f"成交量突破事件（>{event_threshold}x 均值）结合 {momentum_periods} 日动量确认。"
            "事件标记潜在机会，动量确认方向。"
            "因子值 = 事件标记 × 动量，仅在事件发生且动量为正时激活。"
        ),
        feature=f"volume_spike({event_threshold}x) * momentum({momentum_periods}d)",
        universe_mode="static_snapshot",
        universe_label="静态股票快照",
        read_lookback=total_lookback,
        label_tail=20,
        observation_time="close",
        decision_time="next_open",
        label_price="close",
        direction=1,  # Buy event + positive momentum
        qualification_comparison="strict",
        qualification_thresholds={
            "min_mean_rank_ic": 0.015,  # Slightly lower threshold for event factors
            "min_rank_ic_ir": 0.4,
            "min_coverage": 0.6,  # Events are sparse
        },
        preprocessing=("winsorize", "zscore"),
    )

    return graph, definition


FACTOR_FACTORY = build_factor
