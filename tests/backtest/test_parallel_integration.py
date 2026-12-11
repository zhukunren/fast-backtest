"""Isolated subprocess integration tests for panel feature parallelism."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pandas as pd
import pytest

from app.offline_smoke_service import materialize_offline_smoke_data, offline_smoke_environment

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]
_CHILD = textwrap.dedent("""
    import json
    from unittest.mock import patch
    from config import get_config, apply_config_overrides
    from core.contracts.execution import get_execution_policy
    from strategies.api import load_strategy_descriptor
    from tests_support.backtest_execution import compute_test_backtest
    from tools._support.performance.rewrite_acceptance_projection import financial_digest_from_result

    cfg = apply_config_overrides(get_config(reload=True), {"panel.daily_fields": (), "run.run_mode": "curve"})
    descriptor = load_strategy_descriptor(cfg.strategy.module)
    # The fixture has 252 rows. Its memory use is bounded independently of
    # host memory pressure, so exercise the requested worker count in CI.
    with patch("backtest.runners.batch_parallel_common._memory_safe_kernel_threads",
               side_effect=lambda rows, requested, **kwargs: (requested, None)):
        result = compute_test_backtest(
            cfg.backtest.start_time, cfg.backtest.end_time, cfg=cfg,
            spec=descriptor.spec, strategy=descriptor.strategy, strategy_descriptor=descriptor,
            execution_policy=get_execution_policy(cfg), risk_cfg=descriptor.risk_control,
            run_id="parallel_integration",
        )
    digest, payload = financial_digest_from_result(result)
    print(json.dumps({"digest": digest, "payload": payload, "timings": dict(result.timings_sec),
                      "counts": result.diagnostics.values["stage_counts"]}))
""")


@pytest.fixture
def isolated_environment(tmp_path):
    sample_dir = tmp_path / "prices"
    materialize_offline_smoke_data(sample_dir)
    source = pd.read_csv(sample_dir / "prices" / "300001.SZ.csv")
    codes = [f"{300001 + index:06d}.SZ" for index in range(4)]
    for index, code in enumerate(codes):
        frame = source.copy()
        frame["stock_code"] = code
        for column in ("open", "high", "low", "close"):
            frame[column] += index
        frame["amount"] = frame["close"] * frame["volume"] / 1000.0
        frame.to_csv(sample_dir / "prices" / f"{code}.csv", index=False)
    pd.DataFrame({"stock_code": codes, "stock_name": ["SMOKE"] * len(codes)}).to_csv(
        sample_dir / "stock_basic.csv", index=False
    )
    with offline_smoke_environment(sample_dir, profile_timing=True):
        yield os.environ.copy()


def _run(env, *, workers, threshold=0, strategy="strategies.templates.native_feature_graph_template"):
    child_env = dict(env)
    child_env.update(
        KERNEL_THREADS=str(workers),
        PARALLEL_PARTITION_THRESHOLD=str(threshold),
        STRATEGY_MODULE=strategy,
        PYTHONIOENCODING="utf-8",
    )
    completed = subprocess.run(
        [sys.executable, "-c", _CHILD],
        cwd=ROOT,
        env=child_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    return json.loads(completed.stdout.splitlines()[-1])


def test_parallel_vs_sequential_equivalence(isolated_environment):
    sequential = _run(isolated_environment, workers=1)
    parallel = _run(isolated_environment, workers=4)
    assert "batch_panel_parallel_execution" not in sequential["timings"]
    assert "batch_panel_parallel_execution" in parallel["timings"]
    assert sequential["counts"]["batch_shared_parallel_stock_tasks"] == 0
    assert parallel["counts"]["batch_shared_parallel_stock_tasks"] == 4
    assert "batch_shared_parallel_stock_tasks" not in parallel["timings"]
    assert sequential["payload"] == parallel["payload"]
    assert sequential["digest"] == parallel["digest"]


def test_parallel_market_features_keep_complete_cross_sections(isolated_environment):
    strategy = "strategy_library.validated.codex_2021_now_star_chinext_3x2"
    sequential = _run(isolated_environment, workers=1, strategy=strategy)
    parallel = _run(isolated_environment, workers=4, strategy=strategy)
    assert "batch_panel_parallel_execution" in parallel["timings"]
    assert "batch_panel_cross_section" in parallel["timings"]
    assert sequential["digest"] == parallel["digest"]


def test_parallel_below_threshold(isolated_environment):
    result = _run(isolated_environment, workers=4, threshold=10_000_000)
    assert "batch_panel_parallel_execution" not in result["timings"]
    assert "batch_panel_build_features" in result["timings"]


def test_deterministic_parallel_execution(isolated_environment):
    first = _run(isolated_environment, workers=4)
    second = _run(isolated_environment, workers=4)
    assert "batch_panel_parallel_execution" in first["timings"]
    assert first["payload"] == second["payload"]
    assert first["digest"] == second["digest"]
