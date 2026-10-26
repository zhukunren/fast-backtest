"""Tests for stock-range panel partitioning and positional merging."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from app.runtime_host import ResourceBudget
from app.runtime_request import ResourceRequest, RuntimeRequest
from backtest.engine_batch_parallel_common import (
    ParallelExecutionPlan,
    _memory_safe_kernel_threads,
    _parallel_worker_scratch_bytes,
    _reserve_parallel_execution_plan,
    _resolve_parallel_execution_plan,
    _runtime_resource_handles,
    resolve_parallel_execution_plan,
)
from backtest.engine_batch_parallel_support import _check_partition_safety, _should_use_parallel_partitioning
from backtest.engines.panel_wave_executor import PanelWaveExecutor
from backtest.panel_native import PricePanel
from core.panel_storage import frame_memory_bytes
from strategies.base import BaseStrategy

pytestmark = pytest.mark.unit


def _make_test_panel(n_stocks: int, n_dates: int) -> pd.DataFrame:
    dates = pd.date_range("2020-01-01", periods=n_dates, freq="D")
    rows = []
    for stock_index in range(n_stocks):
        code = f"{stock_index:06d}.SZ"
        for date_index, date in enumerate(dates):
            rows.append(
                {
                    "stock_code": code,
                    "trade_date": date,
                    "close": 10.0 + stock_index + date_index / 100.0,
                    "volume": 1_000_000 + date_index,
                }
            )
    return pd.DataFrame(rows)


def _make_mock_cfg(threshold=100_000, max_partitions=32):
    return SimpleNamespace(
        performance=SimpleNamespace(parallel_partition_threshold=threshold, parallel_partition_max=max_partitions)
    )


def _make_descriptor(*, strategy=None, cross_section_transforms=()):
    return SimpleNamespace(
        strategy=BaseStrategy() if strategy is None else strategy,
        plan=SimpleNamespace(parallel_feature_safe=True),
        advanced=SimpleNamespace(cross_section_transforms=cross_section_transforms),
    )


@pytest.mark.parametrize(
    ("use_market_features", "cross_section_transforms"), [(False, ()), (True, ()), (False, (("feature", "rank"),))]
)
def test_partition_safety_allows_stock_local_feature_stage(use_market_features, cross_section_transforms):
    descriptor = _make_descriptor(cross_section_transforms=cross_section_transforms)
    spec = SimpleNamespace(feature_scope="stock", use_market_features=use_market_features)

    is_safe, reason = _check_partition_safety(descriptor, spec)

    assert is_safe is True
    assert reason is None


def test_partition_safety_rejects_cross_section_scope():
    is_safe, reason = _check_partition_safety(_make_descriptor(), SimpleNamespace(feature_scope="cross_section"))

    assert is_safe is False
    assert "stock-local" in reason


def test_partition_safety_rejects_strategy_instance_state():
    strategy = BaseStrategy()
    strategy.cache = {}

    is_safe, reason = _check_partition_safety(
        _make_descriptor(strategy=strategy), SimpleNamespace(feature_scope="stock")
    )

    assert is_safe is False
    assert "mutable runtime state" in reason


def test_partition_safety_rejects_custom_state_lifecycle():
    class StatefulStrategy(BaseStrategy):
        def reset_runtime_state(self) -> None:
            return None

    is_safe, reason = _check_partition_safety(
        _make_descriptor(strategy=StatefulStrategy()), SimpleNamespace(feature_scope="stock")
    )

    assert is_safe is False
    assert "runtime-state lifecycle" in reason


def test_parallel_partitioning_requires_threshold():
    use_parallel, reason = _should_use_parallel_partitioning(
        panel_row_count=50_000,
        kernel_threads=4,
        descriptor=_make_descriptor(),
        spec=SimpleNamespace(feature_scope="stock"),
        cfg=_make_mock_cfg(),
    )

    assert use_parallel is False
    assert "below threshold" in reason


def test_parallel_partitioning_requires_explicit_pure_kernel():
    descriptor = _make_descriptor()
    descriptor.plan = SimpleNamespace(parallel_feature_safe=False)

    use_parallel, reason = _should_use_parallel_partitioning(
        panel_row_count=200_000,
        kernel_threads=4,
        descriptor=descriptor,
        spec=SimpleNamespace(feature_scope="stock"),
        cfg=_make_mock_cfg(),
    )

    assert use_parallel is False
    assert "pure stock feature kernel" in reason


def test_large_stock_local_panel_is_parallel_candidate():
    use_parallel, reason = _should_use_parallel_partitioning(
        panel_row_count=200_000,
        kernel_threads=4,
        descriptor=_make_descriptor(),
        spec=SimpleNamespace(feature_scope="stock"),
        cfg=_make_mock_cfg(),
    )

    assert use_parallel is True
    assert reason is None


def test_memory_guard_does_not_change_small_panels(monkeypatch):
    monkeypatch.setattr("psutil.virtual_memory", lambda: SimpleNamespace(available=8 * 1024**3))
    workers, reason = _memory_safe_kernel_threads(200_000, 24, panel_memory_bytes=64 * 1024**2)

    assert workers == 24
    assert reason is None


def test_memory_guard_disables_large_panel_when_available_memory_is_low(monkeypatch):
    import psutil

    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(available=1_500 * 1024**2))

    workers, reason = _memory_safe_kernel_threads(2_000_000, 24, panel_memory_bytes=512 * 1024**2)

    assert workers == 1
    assert reason and "可用内存不足" in reason


def test_memory_guard_reserves_shared_panel_and_thread_scratch(monkeypatch):
    import psutil

    frame = _make_test_panel(n_stocks=4, n_dates=3)
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(available=600 * 1024**2))

    workers, reason = _memory_safe_kernel_threads(
        len(frame), 4, panel_memory_bytes=frame_memory_bytes(frame), stock_count=4, max_partitions=4
    )

    assert workers == 1
    assert reason and "可用内存不足" in reason


@pytest.mark.parametrize(("available_mb", "expected_workers"), [(600, 1), (2048, 5), (8192, 24)])
def test_memory_guard_preserves_budget_after_panel_is_sealed(monkeypatch, available_mb, expected_workers):
    import psutil

    frame = _make_test_panel(n_stocks=24, n_dates=3)
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(available=available_mb * 1024**2))
    before = _memory_safe_kernel_threads(len(frame), 24, panel_memory_bytes=frame_memory_bytes(frame), stock_count=24)
    panel = PricePanel.from_frame(frame)

    after = _memory_safe_kernel_threads(len(frame), 24, panel_memory_bytes=frame_memory_bytes(frame), stock_count=24)

    assert before[0] == expected_workers
    assert after == before
    assert (
        _memory_safe_kernel_threads(len(frame), 24, panel_memory_bytes=frame_memory_bytes(frame), stock_count=24)
        == before
    )
    assert not panel.stock_code_by_row.flags.writeable
    assert not np.shares_memory(panel.stock_code_by_row, frame["stock_code"].to_numpy(copy=False))
    assert frame["stock_code"].to_numpy(copy=False).flags.writeable


def test_memory_guard_fails_closed_when_estimation_raises(monkeypatch):
    import psutil

    frame = _make_test_panel(n_stocks=24, n_dates=3)
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(available=16 * 1024**3))

    def unavailable_memory_usage(*arguments, **keywords):
        raise ValueError("cannot estimate column memory")

    monkeypatch.setattr(pd.Series, "memory_usage", unavailable_memory_usage)

    with pytest.raises(ValueError, match="cannot estimate"):
        frame_memory_bytes(frame)
    workers, reason = _memory_safe_kernel_threads(len(frame), 24, panel_memory_bytes=None)
    assert workers == 1
    assert reason and "无法估算 panel 内存" in reason


def test_sealed_panel_memory_estimate_matches_pandas_without_mutation():
    frame = _make_test_panel(n_stocks=4, n_dates=3)
    frame["label"] = pd.Series(["行业", "longer label", None] * 4, dtype=object)
    frame["object_number"] = pd.Series([1, 2.0, np.nan] * 4, dtype=object)
    frame["category"] = pd.Categorical(["first", "second", "third"] * 4)
    expected_bytes = int(frame.memory_usage(index=True, deep=True).sum())
    expected_frame = frame.copy(deep=True)
    panel = PricePanel.from_frame(frame)
    column_arrays = dict(panel.columns)

    actual_bytes = frame_memory_bytes(frame)

    assert actual_bytes == expected_bytes
    pd.testing.assert_frame_equal(frame, expected_frame)
    for name, values in column_arrays.items():
        assert panel.columns[name] is values
        assert not values.flags.writeable


def test_memory_guard_keeps_declared_scratch_budget_after_seal(monkeypatch):
    import psutil

    frame = _make_test_panel(n_stocks=4, n_dates=3)
    PricePanel.from_frame(frame)
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(available=2 * 1024**3))

    without_scratch = _memory_safe_kernel_threads(2_000_000, 4, panel_memory_bytes=frame_memory_bytes(frame))
    workers, reason = _memory_safe_kernel_threads(
        2_000_000, 4, panel_memory_bytes=frame_memory_bytes(frame), scratch_bytes_per_row=1024
    )

    assert without_scratch == (4, None)
    assert workers == 1
    assert reason and "可用内存不足" in reason


def test_host_parallel_plan_reserves_actual_workers_and_scratch():
    budget = ResourceBudget(memory_bytes=2 * 1024**3, cpu_tokens=4)
    request = RuntimeRequest(run_id="panel-plan", resource_request=ResourceRequest())
    reservation = budget.reserve(request.resource_request, run_id=request.run_id)
    resources = SimpleNamespace(host=SimpleNamespace(resource_budget=budget), reservation=reservation, request=request)

    try:
        plan = _resolve_parallel_execution_plan(
            24,
            panel_row_count=200_000,
            units=8,
            panel_memory_bytes=frame_memory_bytes(_make_test_panel(n_stocks=8, n_dates=4)),
            max_partitions=24,
            threshold=0,
            runtime_resources=resources,
        )

        assert plan.requested_workers == 24
        assert plan.actual_workers == 4
        assert plan.cpu_tokens == 4
        assert plan.additional_cpu_tokens == 3
        assert plan.scratch_bytes > 0
        _reserve_parallel_execution_plan(plan, resources)
        assert budget.snapshot().active_cpu_tokens == 4
        assert budget.snapshot().active_memory_bytes == plan.additional_memory_bytes
    finally:
        reservation.release()

    assert budget.snapshot().used_memory_bytes == 0
    assert budget.snapshot().active_cpu_tokens == 0


def test_host_parallel_plan_fails_closed_when_scratch_budget_is_too_small():
    budget = ResourceBudget(memory_bytes=400 * 1024**2, cpu_tokens=8)
    request = RuntimeRequest(run_id="panel-low-memory")
    reservation = budget.reserve(request.resource_request, run_id=request.run_id)
    resources = SimpleNamespace(host=SimpleNamespace(resource_budget=budget), reservation=reservation, request=request)

    try:
        plan = _resolve_parallel_execution_plan(
            8,
            panel_row_count=200_000,
            units=8,
            panel_memory_bytes=frame_memory_bytes(_make_test_panel(n_stocks=8, n_dates=4)),
            max_partitions=8,
            threshold=0,
            runtime_resources=resources,
        )
        assert plan.actual_workers == 1
        assert plan.reason and "scratch" in plan.reason
    finally:
        reservation.release()


def test_panel_wave_halo_and_non_parallel_nodes_are_barriers():
    executor = PanelWaveExecutor(descriptor=SimpleNamespace(), executor=object(), workers=4)
    nodes = tuple(
        SimpleNamespace(node_id=name, scope=scope, halo=halo, deterministic=deterministic, parallel_safe=parallel_safe)
        for name, scope, halo, deterministic, parallel_safe in (
            ("date-pure-a", "date", 0, True, True),
            ("date-halo", "date", 2, True, True),
            ("date-pure-b", "date", 0, True, True),
            ("date-opaque", "date", 0, True, False),
            ("date-pure-c", "date", 0, True, True),
        )
    )

    waves = executor._node_waves(nodes)

    assert [[node.node_id for node in wave] for wave in waves] == [
        ["date-pure-a"],
        ["date-halo"],
        ["date-pure-b"],
        ["date-opaque"],
        ["date-pure-c"],
    ]


def test_common_parallel_planner_covers_serial_memory_and_budget_paths(monkeypatch):
    import psutil

    assert (
        _parallel_worker_scratch_bytes(panel_bytes=-1, row_count=0, partition_count=1, scratch_bytes_per_row=-1)
        == 256 * 1024**2
    )
    assert _runtime_resource_handles(None) == (None, None)
    assert _runtime_resource_handles(SimpleNamespace()) == (None, None)

    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(available=8 * 1024**3))
    assert _memory_safe_kernel_threads(10, 1, panel_memory_bytes=4096) == (1, None)
    assert _memory_safe_kernel_threads(10, 4, panel_memory_bytes=4096) == (4, None)
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(available=2 * 1024**3))
    limited_workers = _memory_safe_kernel_threads(2_000_000, 8, panel_memory_bytes=4096)
    assert limited_workers[0] < 8
    assert limited_workers[1] and "限制" in limited_workers[1]

    frame = _make_test_panel(n_stocks=2, n_dates=2)
    plan = resolve_parallel_execution_plan(
        2,
        panel_row_count=len(frame),
        units=2,
        panel_memory_bytes=frame_memory_bytes(frame),
        max_partitions=3,
        scratch_bytes_per_row=2,
        runtime_resources=None,
        inner=1,
    )
    assert plan.actual_workers == 2
    assert plan.reason is None

    budget = ResourceBudget(memory_bytes=256 * 1024**2, cpu_tokens=1)
    request = RuntimeRequest(run_id="common-budget", resource_request=ResourceRequest())
    reservation = budget.reserve(request.resource_request, run_id=request.run_id)
    resources = SimpleNamespace(host=SimpleNamespace(resource_budget=budget), reservation=reservation, request=request)
    try:
        failed = resolve_parallel_execution_plan(
            4,
            panel_row_count=2_000_000,
            units=4,
            panel_memory_bytes=frame_memory_bytes(frame),
            max_partitions=4,
            scratch_bytes_per_row=1024,
            runtime_resources=resources,
            inner=1,
        )
        assert failed.actual_workers == 1
        assert failed.reason and "CPU" in failed.reason
        assert _runtime_resource_handles(resources)[0] is budget
    finally:
        reservation.release()


@pytest.mark.parametrize(
    "requested,rows,units,threshold,auto_mode,observed,expected_workers",
    [
        (1, 20, 4, 0, False, None, 1),
        (4, 20, 4, 21, False, None, 1),
        (4, 20, 1, 0, False, None, 1),
        (4, 20, 4, 0, True, 0.01, 1),
        (4, 20, 4, 0, False, None, 4),
        (4, 20, 4, 0, True, 0.1, 4),
    ],
)
def test_parallel_plans_share_one_result_contract(
    requested, rows, units, threshold, auto_mode, observed, expected_workers
) -> None:
    plan = _resolve_parallel_execution_plan(
        requested,
        panel_row_count=rows,
        units=units,
        panel_memory_bytes=4096,
        max_partitions=4,
        threshold=threshold,
        auto_mode=auto_mode,
        observed_seconds=observed,
    )
    assert type(plan) is ParallelExecutionPlan
    assert plan.actual_workers == expected_workers
    assert plan.cpu_tokens == expected_workers
    assert (plan.scratch_bytes == 0) == (expected_workers == 1)
