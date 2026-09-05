from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from types import SimpleNamespace

from backtest.panel_native import ColumnStore, FeatureBatch, PanelView, PricePanel, SignalBatch
from core.exceptions import StrategyError
from strategies.base import BaseStrategy
from strategies.protocol import (
    FeatureGraph,
    PanelFeatureStrategyLike,
    PanelSignalStrategyLike,
    SingleSignalStrategyLike,
    StrategyPlan,
    StrategyLike,
    StockFeatureKernel,
)


pytestmark = pytest.mark.unit


class _MetaOnlyStrategy:
    STRATEGY_META = {}


class _PanelStrategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "panel",
    }
    STRATEGY_SEMANTICS = {"strategy_type": "trend_following"}
    STRATEGY_DESCRIPTION = {"ranking": "Rank by score."}
    STRATEGY_LIMITS = {"max_rolling_window": 250}

    def compute_features(self, panel: PanelView) -> FeatureBatch:
        return FeatureBatch(columns={"feature": np.arange(panel.row_count, dtype=float)})

    def compute_signals(self, panel: PanelView) -> SignalBatch:
        return SignalBatch(
            buy_raw=np.zeros(panel.row_count, dtype=bool),
            sell_raw=np.zeros(panel.row_count, dtype=bool),
            columns={"score": np.zeros(panel.row_count, dtype=float)},
        )


class _SingleStrategy(BaseStrategy):
    STRATEGY_META = {
        "strategy_contract_version": "2.0",
        "execution_mode": "single",
    }

    def build_single_signals(self, frame: pd.DataFrame) -> pd.DataFrame:
        return frame.copy()


class _StockKernel:
    kernel_id = "test_stock_kernel"
    scope = "stock"
    deterministic = True
    parallel_safe = True

    def execute(self, panel: PanelView) -> FeatureBatch:
        return FeatureBatch(
            columns={"kernel_feature": np.asarray(panel.column("close"), dtype=float).copy()}
        )


class _RecordingStockKernel:
    kernel_id = "recording_stock_kernel"
    scope = "stock"
    deterministic = True
    parallel_safe = True

    def __init__(self) -> None:
        self.calls: list[tuple[int, tuple[str, ...]]] = []

    def execute(self, panel: PanelView) -> FeatureBatch:
        self.calls.append((panel.row_count, tuple(panel.column("stock_code"))))
        return FeatureBatch(
            columns={"kernel_feature": np.asarray(panel.column("close"), dtype=float).copy()}
        )


def test_strategy_like_keeps_execution_hooks_optional() -> None:
    strategy = _MetaOnlyStrategy()

    assert isinstance(strategy, StrategyLike)
    assert not isinstance(strategy, PanelFeatureStrategyLike)
    assert not isinstance(strategy, PanelSignalStrategyLike)
    assert not isinstance(strategy, SingleSignalStrategyLike)


def test_explicit_panel_strategy_exposes_panel_protocol_hooks() -> None:
    strategy = _PanelStrategy()

    assert isinstance(strategy, StrategyLike)
    assert isinstance(strategy, PanelFeatureStrategyLike)
    assert isinstance(strategy, PanelSignalStrategyLike)
    assert not isinstance(strategy, SingleSignalStrategyLike)


def test_explicit_single_strategy_exposes_only_single_protocol_hook() -> None:
    strategy = _SingleStrategy()

    assert isinstance(strategy, SingleSignalStrategyLike)
    assert not isinstance(strategy, PanelFeatureStrategyLike)
    source = pd.DataFrame({"score": [1.0]})
    assert strategy.build_single_signals(source).equals(source)


def test_strategy_class_preserves_authoring_metadata() -> None:
    strategy = _PanelStrategy()

    assert strategy.STRATEGY_SEMANTICS["strategy_type"] == "trend_following"
    assert strategy.STRATEGY_DESCRIPTION["ranking"] == "Rank by score."
    assert strategy.STRATEGY_LIMITS["max_rolling_window"] == 250


def test_strategy_plan_compiles_each_execution_mode_without_wrapper_selection() -> None:
    panel = _PanelStrategy()
    panel_plan = StrategyPlan.compile(
        module_path="tests.panel",
        strategy=panel,
        execution_mode="panel",
        contract_hash="contract-panel",
        hooks=("compute_signals", "compute_features"),
    )
    assert panel_plan.execution_mode == "panel"
    assert panel_plan.feature_stage.__self__ is panel
    assert panel_plan.signal_stage.__self__ is panel
    assert panel_plan.single_stage is None
    assert panel_plan.to_dict()["stages"] == {
        "panel_features": True,
        "panel_signals": True,
        "single_signals": False,
        "target_weights": False,
    }

    single = _SingleStrategy()
    single_plan = StrategyPlan.compile(
        module_path="tests.single",
        strategy=single,
        execution_mode="single",
        hooks=("build_single_signals",),
    )
    assert single_plan.execution_mode == "single"
    assert single_plan.single_stage.__self__ is single
    assert single_plan.feature_stage is None
    assert single_plan.signal_stage is None


def test_strategy_plan_rejects_missing_mode_hook() -> None:
    with pytest.raises(StrategyError, match="requires callable hook"):
        StrategyPlan.compile(
            module_path="tests.invalid",
            strategy=_MetaOnlyStrategy(),
            execution_mode="panel",
        )


def test_stock_feature_kernel_is_explicitly_marked_for_parallel_execution() -> None:
    assert isinstance(_StockKernel(), StockFeatureKernel)
    plan = StrategyPlan.compile(
        module_path="tests.kernel",
        strategy=_PanelStrategy(),
        execution_mode="panel",
        feature_kernel=_StockKernel(),
    )

    assert plan.parallel_feature_safe is True
    kernel_payload = plan.to_dict()["feature_kernel"]
    assert kernel_payload["kernel_id"] == "test_stock_kernel"
    assert kernel_payload["scope"] == "stock"
    assert kernel_payload["deterministic"] is True
    assert kernel_payload["parallel_safe"] is True
    assert len(kernel_payload["implementation_hash"]) == 64


def test_feature_graph_orders_mixed_scope_nodes_and_binds_implementation_identity() -> None:
    graph = FeatureGraph()
    graph.add(
        node_id="stock_features",
        outputs=("momentum",),
        kernel=_StockKernel(),
        inputs=("close",),
        scope="stock",
        lookback=20,
        parallel_safe=True,
        backend="numba",
        source_hash="stock-implementation-v1",
    )
    graph.add(
        node_id="market_rank",
        outputs=("momentum_rank",),
        kernel=_StockKernel(),
        inputs=("momentum",),
        scope="date",
        parallel_safe=True,
        backend="native",
        source_hash="market-implementation-v1",
    )

    plan = StrategyPlan.compile(
        module_path="tests.mixed_graph",
        strategy=_PanelStrategy(),
        execution_mode="panel",
        feature_graph=graph,
    )

    assert [node.node_id for node in graph.topological_nodes()] == [
        "stock_features",
        "market_rank",
    ]
    assert plan.feature_graph is graph
    assert plan.to_dict()["feature_graph"]["nodes"][1]["scope"] == "date"
    assert plan.plan_hash


def test_feature_graph_rejects_dependency_cycles() -> None:
    graph = FeatureGraph()
    graph.add(
        node_id="first",
        outputs=("first",),
        inputs=("second",),
        kernel=_StockKernel(),
    )
    graph.add(
        node_id="second",
        outputs=("second",),
        inputs=("first",),
        kernel=_StockKernel(),
    )

    with pytest.raises(StrategyError, match="dependency cycle"):
        graph.topological_nodes()


def test_standard_stock_and_date_kernels_preserve_positional_semantics() -> None:
    from strategies.native_kernels import StandardDateKernel, StandardStockKernel

    dates = pd.date_range("2024-01-01", periods=4, freq="D")
    frame = pd.DataFrame(
        [
            {
                "stock_code": code,
                "trade_date": date,
                "close": float(stock_index + date_index + 1),
            }
            for stock_index, code in enumerate(("000001.SZ", "000002.SZ"))
            for date_index, date in enumerate(dates)
        ]
    )
    panel = PricePanel.from_frame(frame)
    store = ColumnStore(panel)
    pct_kernel = StandardStockKernel(
        operation="pct_change",
        input_names=("close",),
        output_name="ret_1",
        periods=1,
    )
    actual_pct = pct_kernel.execute(PanelView(panel, store)).columns["ret_1"]
    expected_pct = (
        frame["close"].groupby(frame["stock_code"], sort=False).pct_change()
        .to_numpy(dtype=float)
    )
    assert np.array_equal(actual_pct, expected_pct, equal_nan=True)

    rank_kernel = StandardDateKernel(
        operation="rank",
        input_name="close",
        output_name="rank",
        ascending=False,
    )
    actual_rank = rank_kernel.execute(PanelView(panel, store)).columns["rank"]
    expected_rank = frame["close"].groupby(frame["trade_date"], sort=False).rank(
        ascending=False,
        method="average",
    ).to_numpy(dtype=float)
    assert np.array_equal(actual_rank, expected_rank, equal_nan=True)

    group_rank_kernel = StandardDateKernel(
        operation="rank",
        input_name="close",
        group_input_name="stock_code",
        output_name="group_rank",
        ascending=True,
    )
    group_rank = group_rank_kernel.execute(PanelView(panel, store)).columns["group_rank"]
    assert group_rank.tolist() == [1.0] * len(frame)


def test_plan_identity_changes_when_kernel_implementation_changes() -> None:
    from strategies.native_kernels import StandardStockKernel

    first = StandardStockKernel(
        operation="pct_change",
        input_names=("close",),
        output_name="return",
        periods=1,
        kernel_id="same-declared-id",
    )
    second = StandardStockKernel(
        operation="pct_change",
        input_names=("close",),
        output_name="return",
        periods=5,
        kernel_id="same-declared-id",
    )
    first_plan = StrategyPlan.compile(
        module_path="tests.kernel_identity",
        strategy=_PanelStrategy(),
        execution_mode="panel",
        feature_kernel=first,
    )
    second_plan = StrategyPlan.compile(
        module_path="tests.kernel_identity",
        strategy=_PanelStrategy(),
        execution_mode="panel",
        feature_kernel=second,
    )

    assert first_plan.plan_hash != second_plan.plan_hash


def test_stock_feature_kernel_is_called_once_per_complete_stock_history() -> None:
    dates = pd.date_range("2024-01-01", periods=3, freq="D")
    frame = pd.DataFrame(
        [
            {"stock_code": code, "trade_date": date, "close": float(index + 1)}
            for index, code in enumerate(("000001.SZ", "000002.SZ"))
            for date in dates
        ]
    )
    panel = PricePanel.from_frame(frame)
    kernel = _RecordingStockKernel()
    strategy = _PanelStrategy()
    plan = StrategyPlan.compile(
        module_path="tests.recording_kernel",
        strategy=strategy,
        execution_mode="panel",
        feature_kernel=kernel,
    )

    from backtest.engines.decision_program_executor import DecisionProgramExecutor

    descriptor = SimpleNamespace(plan=plan, advanced=SimpleNamespace(cross_section_transforms=()))
    result = DecisionProgramExecutor(
        descriptor=descriptor,
        strategy=strategy,
        spec=SimpleNamespace(use_market_features=False),
        profile_timing=False,
        timings={},
    ).compute_features(panel)

    assert kernel.calls == [
        (3, ("000001.SZ",) * 3),
        (3, ("000002.SZ",) * 3),
    ]
    assert result.column("kernel_feature").tolist() == [1.0] * 3 + [2.0] * 3


def test_stock_feature_kernel_rejects_a_multi_stock_view() -> None:
    dates = pd.date_range("2024-01-01", periods=2, freq="D")
    frame = pd.DataFrame(
        [
            {"stock_code": code, "trade_date": date, "close": 1.0}
            for code in ("000001.SZ", "000002.SZ")
            for date in dates
        ]
    )
    panel = PricePanel.from_frame(frame)
    plan = StrategyPlan.compile(
        module_path="tests.stock_scope",
        strategy=_PanelStrategy(),
        execution_mode="panel",
        feature_kernel=_StockKernel(),
    )

    with pytest.raises(StrategyError, match="exactly one complete stock history"):
        plan.execute_features(PanelView(panel, ColumnStore(panel)))
