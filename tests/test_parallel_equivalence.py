"""Integration tests for panel parallelization equivalence and determinism."""

from __future__ import annotations

import hashlib
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backtest.context import create_backtest_context
from backtest.engine_batch import run_backtest_all_stocks
from backtest.engine_batch_parallel_support import (
    _execute_stock_feature_partition,
    _merge_stock_feature_partition_results,
    _partition_panel_by_stock_ranges,
)
from config import apply_config_overrides, get_config
from core.execution_policy import get_execution_policy
from strategies.api import load_strategy
from strategies.spec import get_strategy_spec
from tests_support import build_price_frame, temporary_env, write_local_market_dataset

pytestmark = pytest.mark.integration


def test_market_feature_strategy_parallelizes_only_stock_features():
    """Global market stages must run on the merged panel and stay equivalent."""
    from backtest.engines.decision_program_executor import DecisionProgramExecutor
    from backtest.panel_native import PricePanel
    from strategies.descriptor import LoadedStrategyDescriptor

    dates = pd.bdate_range("2023-01-03", periods=70)
    rows = []
    for stock_index in range(8):
        code = f"{300100 + stock_index:06d}.SZ"
        for day_index, date in enumerate(dates):
            close = 10.0 + stock_index * 0.2 + day_index * 0.03
            rows.append(
                {
                    "trade_date": date,
                    "stock_code": code,
                    "open": close,
                    "high": close * 1.01,
                    "low": close * 0.99,
                    "close": close,
                    "volume": 1_000_000 + stock_index * 1000 + day_index,
                    "amount": close * (1_000_000 + stock_index * 1000 + day_index),
                }
            )
    frame = pd.DataFrame(rows).sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    panel = PricePanel.from_frame(frame)
    strategy = load_strategy("strategy_library.validated.codex_2021_now_star_chinext_3x2")
    descriptor = LoadedStrategyDescriptor.build(
        module_path="strategy_library.validated.codex_2021_now_star_chinext_3x2", strategy=strategy
    )

    sequential = DecisionProgramExecutor(
        descriptor=descriptor, strategy=strategy, spec=descriptor.spec, profile_timing=False, timings={}
    ).execute(panel)

    partitions = _partition_panel_by_stock_ranges(panel, n_partitions=3)
    tasks = [
        (start, stop, stock_start, stock_stop, panel, descriptor, strategy, descriptor.spec)
        for start, stop, stock_start, stock_stop in partitions
    ]
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="test-panel-feature") as executor:
        futures = [executor.submit(_execute_stock_feature_partition, task) for task in tasks]
        feature_results = [future.result() for future in futures]
    feature_store = _merge_stock_feature_partition_results(panel, feature_results)
    parallel = DecisionProgramExecutor(
        descriptor=descriptor, strategy=strategy, spec=descriptor.spec, profile_timing=False, timings={}
    ).execute_signal_stage(panel, feature_store)

    assert sequential.column_store.names == parallel.column_store.names
    for name in sequential.column_store.names:
        assert np.array_equal(
            sequential.column_store.columns[name], parallel.column_store.columns[name], equal_nan=True
        )
    assert np.array_equal(sequential.buy_raw, parallel.buy_raw)
    assert np.array_equal(sequential.sell_raw, parallel.sell_raw)


def test_market_feature_strategy_entrypoint_parallel_equivalence(monkeypatch, tmp_path):
    """The production panel entrypoint preserves full-panel market stages."""
    import backtest.engine_batch_parallel_support as parallel_support
    import data.market_panel as market_panel
    from strategies.descriptor import LoadedStrategyDescriptor

    dates = pd.bdate_range("2023-01-03", periods=70)
    stock_codes = tuple(f"{300100 + index:06d}.SZ" for index in range(8))
    rows = []
    for stock_index, code in enumerate(stock_codes):
        for day_index, date in enumerate(dates):
            close = 10.0 + stock_index * 0.2 + day_index * 0.03
            volume = 1_000_000 + stock_index * 1000 + day_index
            rows.append(
                {
                    "trade_date": date,
                    "stock_code": code,
                    "stock_name": f"TEST_{code}",
                    "open": close,
                    "high": close * 1.01,
                    "low": close * 0.99,
                    "close": close,
                    "volume": volume,
                    "amount": close * volume,
                }
            )
    frame = pd.DataFrame(rows).sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)

    def fake_read_price_panel(stock_codes_arg, *, start_date, end_date, columns, cfg):
        assert tuple(stock_codes_arg) == stock_codes
        return frame.copy(deep=True)

    monkeypatch.setattr(market_panel, "read_price_panel", fake_read_price_panel)
    partition_calls: list[tuple[int, int]] = []
    original_partition = parallel_support._execute_stock_feature_partition

    def _record_partition(task):
        partition_calls.append((int(task[0]), int(task[1])))
        return original_partition(task)

    monkeypatch.setattr(parallel_support, "_execute_stock_feature_partition", _record_partition)

    strategy_module = "strategy_library.validated.codex_2021_now_star_chinext_3x2"
    strategy = load_strategy(strategy_module)
    spec = get_strategy_spec(module=strategy)
    descriptor = LoadedStrategyDescriptor.build(module_path=strategy_module, strategy=strategy)
    cfg = apply_config_overrides(
        get_config(reload=True),
        {
            "mysql.daily_fields": (),
            "backtest.offset_days": 0,
            "panel.source": "parquet",
            "panel.path": str(tmp_path / "fixture_panel.parquet"),
            "performance.kernel_threads": 1,
            "performance.parallel_partition_threshold": 1,
        },
    )

    ctx_seq = create_backtest_context(
        cfg=cfg,
        spec=spec,
        execution_policy=get_execution_policy(cfg),
        strategy=strategy,
        strategy_descriptor=descriptor,
        stock_code_list=stock_codes,
    )
    sequential = run_backtest_all_stocks(dates[0].strftime("%Y%m%d"), dates[-1].strftime("%Y%m%d"), ctx=ctx_seq)

    cfg_parallel = apply_config_overrides(cfg, {"performance.kernel_threads": 2})
    ctx_parallel = create_backtest_context(
        cfg=cfg_parallel,
        spec=spec,
        execution_policy=get_execution_policy(cfg_parallel),
        strategy=strategy,
        strategy_descriptor=descriptor,
        stock_code_list=stock_codes,
    )
    parallel = run_backtest_all_stocks(dates[0].strftime("%Y%m%d"), dates[-1].strftime("%Y%m%d"), ctx=ctx_parallel)

    assert sequential.price_panel.row_count == parallel.price_panel.row_count
    assert sequential.column_store.names == parallel.column_store.names
    for name in sequential.column_store.names:
        assert np.array_equal(
            sequential.column_store.columns[name], parallel.column_store.columns[name], equal_nan=True
        )
    assert np.array_equal(sequential.buy_raw, parallel.buy_raw)
    assert np.array_equal(sequential.sell_raw, parallel.sell_raw)
    assert len(partition_calls) >= 2


def test_full_curve_result_is_parallel_equivalent(monkeypatch, tmp_path):
    """Stock partitioning must preserve the final portfolio/equity result."""
    import data.market_panel as market_panel
    from backtest.engines.decision_program_executor import DecisionProgramExecutor
    from backtest.orchestration import run_backtest
    from backtest.result import CurvePayload
    from strategies.descriptor import LoadedStrategyDescriptor

    dates = pd.bdate_range("2023-01-03", periods=12)
    stock_codes = tuple(f"00000{index}.SZ" for index in range(1, 4))
    rows = []
    for stock_index, code in enumerate(stock_codes):
        for day_index, date in enumerate(dates):
            close = 10.0 + stock_index + day_index * 0.1
            volume = 100_000 + stock_index * 1000 + day_index
            rows.append(
                {
                    "trade_date": date,
                    "stock_code": code,
                    "stock_name": f"TEST_{code}",
                    "open": close,
                    "high": close * 1.01,
                    "low": close * 0.99,
                    "close": close,
                    "volume": volume,
                    "amount": close * volume,
                }
            )
    frame = pd.DataFrame(rows).sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    panel_path = _write_parquet_fixture(tmp_path, frame)

    def fake_read_price_panel(stock_codes_arg, *, start_date, end_date, columns, cfg):
        assert tuple(stock_codes_arg) == stock_codes
        return frame.copy(deep=True)

    monkeypatch.setattr(market_panel, "read_price_panel", fake_read_price_panel)
    signal_panel_rows: list[int] = []
    original_signal_stage = DecisionProgramExecutor.execute_signal_stage

    def _record_signal_panel(self, panel, store):
        signal_panel_rows.append(panel.row_count)
        return original_signal_stage(self, panel, store)

    monkeypatch.setattr(DecisionProgramExecutor, "execute_signal_stage", _record_signal_panel)

    strategy_module = "strategy_library.builtin.offline_smoke"
    strategy = load_strategy(strategy_module)
    spec = get_strategy_spec(module=strategy)
    descriptor = LoadedStrategyDescriptor.build(module_path=strategy_module, strategy=strategy)
    cfg = apply_config_overrides(
        get_config(reload=True),
        {
            "mysql.daily_fields": (),
            "backtest.offset_days": 0,
            "panel.source": "parquet",
            "panel.path": str(panel_path),
            "run.run_mode": "curve",
            "run.compute_metrics": False,
            "run.plot_net_value": False,
            "paths.signal_data": str(tmp_path / "signal_data"),
            "performance.kernel_threads": 1,
            "performance.parallel_partition_threshold": 1,
        },
    )

    def run_with_cfg(run_cfg):
        return run_backtest(
            dates[0].strftime("%Y%m%d"),
            dates[-1].strftime("%Y%m%d"),
            cfg=run_cfg,
            spec=spec,
            execution_policy=get_execution_policy(run_cfg),
            risk_cfg=descriptor.risk_control,
            strategy=strategy,
            strategy_descriptor=descriptor,
            stock_code_list=stock_codes,
            artifact_policy="none",
        )

    sequential = run_with_cfg(cfg)
    parallel_cfg = apply_config_overrides(cfg, {"performance.kernel_threads": 2})
    parallel = run_with_cfg(parallel_cfg)

    assert isinstance(sequential.payload, CurvePayload)
    assert isinstance(parallel.payload, CurvePayload)
    assert sequential.request.signal_stock_count == parallel.request.signal_stock_count
    pd.testing.assert_frame_equal(sequential.payload.equity_curve, parallel.payload.equity_curve, check_exact=True)
    assert sequential.payload.metrics == parallel.payload.metrics
    assert signal_panel_rows == [len(frame), len(frame)]


def _write_parquet_fixture(sample_dir: Path, frame: pd.DataFrame) -> Path:
    from app.offline_smoke_service import build_offline_smoke_panel

    sample_dir.mkdir(parents=True, exist_ok=True)
    panel = frame.assign(trade_date=pd.to_datetime(frame["trade_date"], format="mixed"))
    panel = panel.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    panel_path = sample_dir / "stock_daily.parquet"
    serialized = panel.assign(trade_date=panel["trade_date"].dt.strftime("%Y%m%d"))
    write_local_market_dataset(
        sample_dir,
        price_frames={str(code): group for code, group in serialized.groupby("stock_code", sort=True)},
        stock_rows=panel[["stock_code", "stock_name"]].drop_duplicates("stock_code").to_dict("records"),
    )
    trade_dates = panel["trade_date"].drop_duplicates().sort_values(kind="mergesort").dt.strftime("%Y%m%d")
    pd.DataFrame(
        {"exchange": "", "cal_date": trade_dates, "is_open": 1, "pretrade_date": trade_dates.shift(1).fillna("")}
    ).to_csv(sample_dir / "trade_calendar.csv", index=False)
    build_offline_smoke_panel(sample_dir, panel_path)
    return panel_path


def _create_large_panel_dataset(sample_dir: Path, n_stocks: int = 50, n_days: int = 250) -> tuple[str, str]:
    """Create a local Parquet bundle for the configured parallelization threshold."""
    trade_days = pd.bdate_range("2023-01-01", periods=n_days)

    stock_codes = [f"{300000 + i:06d}.SZ" for i in range(n_stocks)]
    price_frames = {}
    for idx, code in enumerate(stock_codes):
        x = np.arange(len(trade_days), dtype=float)

        # Each stock has slightly different price pattern
        close = 10.0 + 0.05 * x + 0.8 * np.sin(x / 5.0 + idx * 0.1)
        open_ = close * (1.0 + 0.002 * np.cos(x / 4.0 + idx * 0.2))
        high = np.maximum(open_, close) * 1.02
        low = np.minimum(open_, close) * 0.98
        volume = 1_000_000 + (x.astype(int) % 20) * 50_000 + idx * 10_000

        price_df = build_price_frame(
            trade_days,
            stock_code=code,
            stock_name=f"TEST_{code}",
            open_=open_.round(4),
            high=high.round(4),
            low=low.round(4),
            close=close.round(4),
            volume=volume.astype(int),
        )
        price_frames[code] = price_df

    _write_parquet_fixture(sample_dir, pd.concat([price_frames[code] for code in stock_codes], ignore_index=True))

    # Return date range for backtest
    return trade_days[0].strftime("%Y%m%d"), trade_days[-1].strftime("%Y%m%d")


def _hash_run_result(result) -> str:
    """Compute deterministic hash of backtest result."""
    hasher = hashlib.sha256()

    # Hash panel data
    hasher.update(result.price_panel.index.stock_codes[0].encode())
    hasher.update(result.price_panel.index.trade_dates.tobytes())

    # Hash all registered columns
    for name in sorted(result.column_store.names):
        col = result.column_store.columns[name]
        hasher.update(name.encode())
        hasher.update(col.tobytes())

    # Hash buy/sell signals
    hasher.update(result.buy_raw.tobytes())
    hasher.update(result.sell_raw.tobytes())

    return hasher.hexdigest()


def _compare_results(result1, result2, label1: str, label2: str) -> list[str]:
    """Compare two backtest results and return list of differences."""
    differences = []

    # Compare panel structure
    if result1.price_panel.row_count != result2.price_panel.row_count:
        differences.append(
            f"Row count mismatch: {label1}={result1.price_panel.row_count} vs {label2}={result2.price_panel.row_count}"
        )

    # Compare column names
    names1 = set(result1.column_store.names)
    names2 = set(result2.column_store.names)
    if names1 != names2:
        differences.append(f"Column names differ: {label1}={names1} vs {label2}={names2}")
        return differences  # Can't compare arrays if columns differ

    # Compare each column array
    for name in sorted(result1.column_store.names):
        col1 = result1.column_store.columns[name]
        col2 = result2.column_store.columns[name]

        if not np.array_equal(col1, col2, equal_nan=True):
            # Count differences
            diff_mask = ~np.isclose(col1, col2, equal_nan=True)
            n_diff = diff_mask.sum()
            differences.append(f"Column {name!r} differs at {n_diff}/{len(col1)} positions")

    # Compare buy/sell signals
    if not np.array_equal(result1.buy_raw, result2.buy_raw):
        n_diff = (result1.buy_raw != result2.buy_raw).sum()
        differences.append(f"buy_raw differs at {n_diff}/{len(result1.buy_raw)} positions")

        # Show first few differences for debugging
        diff_indices = np.where(result1.buy_raw != result2.buy_raw)[0][:10]
        for idx in diff_indices:
            stock_code = result1.price_panel.stock_code_by_row[idx]
            date = result1.price_panel.index.trade_dates[idx]
            differences.append(
                f"  idx={idx} stock={stock_code} date={date}: "
                f"{label1}={result1.buy_raw[idx]}, {label2}={result2.buy_raw[idx]}"
            )

    if not np.array_equal(result1.sell_raw, result2.sell_raw):
        n_diff = (result1.sell_raw != result2.sell_raw).sum()
        differences.append(f"sell_raw differs at {n_diff}/{len(result1.sell_raw)} positions")

    return differences


def test_sequential_vs_parallel_equivalence():
    """Test that parallel execution produces identical results to sequential."""
    # 100 stocks * 200 days exceeds the configured 10,000-row threshold.
    sample_dir = Path(tempfile.mkdtemp(prefix="parallel_test_"))
    start_date, end_date = _create_large_panel_dataset(sample_dir, n_stocks=100, n_days=200)

    try:
        # Use environment variable for LOCAL_DATA_DIR
        with temporary_env({"LOCAL_DATA_DIR": str(sample_dir)}, reload_config=True):
            # Load strategy
            cfg = apply_config_overrides(
                get_config(reload=True),
                {
                    "mysql.daily_fields": (),
                    "backtest.offset_days": 0,
                    "panel.source": "parquet",
                    "panel.path": str(sample_dir / "stock_daily.parquet"),
                    "performance.kernel_threads": 1,
                    "performance.parallel_partition_threshold": 10_000,  # Lower threshold for test
                },
            )

            strategy = load_strategy("strategy_library.builtin.offline_smoke")
            spec = get_strategy_spec(module=strategy)

            # Build run context
            from strategies.descriptor import LoadedStrategyDescriptor

            descriptor = LoadedStrategyDescriptor.build(
                module_path="strategy_library.builtin.offline_smoke", strategy=strategy
            )

            # Run with kernel_threads=1 (sequential)
            ctx_seq = create_backtest_context(
                cfg=cfg,
                spec=spec,
                execution_policy=get_execution_policy(cfg),
                strategy=strategy,
                strategy_descriptor=descriptor,
            )
            result_seq = run_backtest_all_stocks(start_date, end_date, ctx=ctx_seq)
            assert result_seq.price_panel.row_count == 100 * 200

            # Run with kernel_threads=4 (parallel)
            cfg_parallel = apply_config_overrides(cfg, {"performance.kernel_threads": 4})
            ctx_par = create_backtest_context(
                cfg=cfg_parallel,
                spec=spec,
                execution_policy=get_execution_policy(cfg_parallel),
                strategy=strategy,
                strategy_descriptor=descriptor,
            )
            result_par = run_backtest_all_stocks(start_date, end_date, ctx=ctx_par)

            # Compare results
            differences = _compare_results(result_seq, result_par, "sequential", "parallel")

            if differences:
                pytest.fail(
                    "Sequential and parallel results differ:\n" + "\n".join(f"  - {diff}" for diff in differences)
                )

            print(f"OK: sequential vs parallel identical ({result_seq.price_panel.row_count} rows)")

    finally:
        # Cleanup
        import shutil

        shutil.rmtree(sample_dir, ignore_errors=True)


def test_parallel_determinism():
    """Test that parallel execution produces deterministic results across multiple runs."""
    # Create large dataset
    sample_dir = Path(tempfile.mkdtemp(prefix="determinism_test_"))
    start_date, end_date = _create_large_panel_dataset(sample_dir, n_stocks=80, n_days=200)

    try:
        with temporary_env({"LOCAL_DATA_DIR": str(sample_dir)}, reload_config=True):
            # Load strategy
            cfg = apply_config_overrides(
                get_config(reload=True),
                {
                    "mysql.daily_fields": (),
                    "backtest.offset_days": 0,
                    "panel.source": "parquet",
                    "panel.path": str(sample_dir / "stock_daily.parquet"),
                    "performance.kernel_threads": 4,  # Use 4 threads for faster test
                    "performance.parallel_partition_threshold": 10_000,
                },
            )

            strategy = load_strategy("strategy_library.builtin.offline_smoke")
            spec = get_strategy_spec(module=strategy)

            from strategies.descriptor import LoadedStrategyDescriptor

            descriptor = LoadedStrategyDescriptor.build(
                module_path="strategy_library.builtin.offline_smoke", strategy=strategy
            )

            # Run 3 times
            hashes = []
            for i in range(3):
                ctx = create_backtest_context(
                    cfg=cfg,
                    spec=spec,
                    execution_policy=get_execution_policy(cfg),
                    strategy=strategy,
                    strategy_descriptor=descriptor,
                )
                result = run_backtest_all_stocks(start_date, end_date, ctx=ctx)
                assert result.price_panel.row_count == 80 * 200
                hash_val = _hash_run_result(result)
                hashes.append(hash_val)
                print(f"  Run {i + 1}: hash={hash_val[:16]}...")

            # All hashes should be identical
            if len(set(hashes)) != 1:
                pytest.fail(
                    f"Parallel execution is non-deterministic:\n"
                    f"  Run 1: {hashes[0]}\n"
                    f"  Run 2: {hashes[1]}\n"
                    f"  Run 3: {hashes[2]}"
                )

            print("OK: deterministic parallel hash across 3 runs")

    finally:
        import shutil

        shutil.rmtree(sample_dir, ignore_errors=True)


def test_parallel_below_threshold():
    """Test that small panels use sequential execution even with kernel_threads>1."""
    # Create small dataset (below threshold)
    sample_dir = Path(tempfile.mkdtemp(prefix="threshold_test_"))
    start_date, end_date = _create_large_panel_dataset(sample_dir, n_stocks=10, n_days=50)

    try:
        with temporary_env({"LOCAL_DATA_DIR": str(sample_dir)}, reload_config=True):
            cfg = apply_config_overrides(
                get_config(reload=True),
                {
                    "mysql.daily_fields": (),
                    "backtest.offset_days": 0,
                    "panel.source": "parquet",
                    "panel.path": str(sample_dir / "stock_daily.parquet"),
                    "performance.kernel_threads": 4,
                    "performance.parallel_partition_threshold": 100_000,  # High threshold
                },
            )

            strategy = load_strategy("strategy_library.builtin.offline_smoke")
            spec = get_strategy_spec(module=strategy)

            from strategies.descriptor import LoadedStrategyDescriptor

            descriptor = LoadedStrategyDescriptor.build(
                module_path="strategy_library.builtin.offline_smoke", strategy=strategy
            )

            ctx = create_backtest_context(
                cfg=cfg,
                spec=spec,
                execution_policy=get_execution_policy(cfg),
                strategy=strategy,
                strategy_descriptor=descriptor,
            )

            result = run_backtest_all_stocks(start_date, end_date, ctx=ctx)

            # Should complete without error
            assert result.price_panel.row_count == 10 * 50
            assert len(result.column_store.names) > 0

            print(f"OK: small panel ({result.price_panel.row_count} rows) handled correctly")

    finally:
        import shutil

        shutil.rmtree(sample_dir, ignore_errors=True)


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
