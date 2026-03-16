from __future__ import annotations

import json
from pathlib import Path

from tools.build_submission_evidence import (
    build_readiness_summary,
    collect_run_meta_rows,
    select_latest_strategy_runs,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _run_meta_payload(
    *,
    run_id: str,
    timestamp: str,
    strategy_module: str,
    engine: str,
    cost_enable: bool,
    git_commit: str = "",
    git_dirty: bool | None = None,
    cum_return: float = 0.1,
) -> dict:
    git_payload = None
    if git_commit or git_dirty is not None:
        git_payload = {
            "commit": git_commit,
            "branch": "main",
            "dirty": git_dirty,
        }
    return {
        "run_id": run_id,
        "timestamp": timestamp,
        "strategy_module": strategy_module,
        "backtest": {
            "start_time": "20240101",
            "end_time": "20241231",
            "fast_pipeline": True,
            "offset_days": 250,
        },
        "config": {
            "backtest": {
                "universe_prefixes": ["300", "688"],
            },
            "portfolio": {
                "engine": engine,
            },
            "transaction_cost": {
                "enable": cost_enable,
            },
            "trade_constraints": {
                "require_next_bar": True,
            },
            "run": {
                "compute_metrics": False,
                "quiet": True,
            },
            "ai": {
                "provider": "qwen",
                "model": "qwen-plus",
            },
        },
        "git": git_payload,
        "result": {
            "cum_return": cum_return,
            "max_drawdown": 0.12,
            "actual_segment_win_rate": 0.45,
            "actual_segment_trade_count": 123,
            "actual_segment_avg_trade_return": 0.01,
        },
        "duration_sec": 12.3,
    }


def test_collect_submission_rows_and_select_latest_strategy_runs(tmp_path: Path) -> None:
    _write_json(
        tmp_path / "output" / "run_meta" / "20260316_root.json",
        _run_meta_payload(
            run_id="20260316_root",
            timestamp="2026-03-16T10:00:00",
            strategy_module="strategies.qualified.root_strategy",
            engine="legacy",
            cost_enable=False,
            git_commit="abc123",
            git_dirty=False,
            cum_return=0.2,
        ),
    )
    _write_json(
        tmp_path / "output" / "library" / "alpha" / "run_meta" / "20260316_older.json",
        _run_meta_payload(
            run_id="20260316_older",
            timestamp="2026-03-16T09:00:00",
            strategy_module="strategies.qualified.alpha",
            engine="legacy",
            cost_enable=False,
            git_commit="abc123",
            git_dirty=False,
            cum_return=0.1,
        ),
    )
    _write_json(
        tmp_path / "output" / "library" / "alpha" / "run_meta" / "20260316_latest.json",
        _run_meta_payload(
            run_id="20260316_latest",
            timestamp="2026-03-16T11:00:00",
            strategy_module="strategies.qualified.alpha",
            engine="slot",
            cost_enable=True,
            git_commit="def456",
            git_dirty=False,
            cum_return=0.3,
        ),
    )

    rows = collect_run_meta_rows(tmp_path)
    assert len(rows) == 3

    latest_rows = select_latest_strategy_runs(rows)
    assert [row["strategy_slug"] for row in latest_rows] == ["alpha", "root_strategy"]
    alpha_row = latest_rows[0]
    assert alpha_row["run_id"] == "20260316_latest"
    assert alpha_row["engine"] == "slot"
    assert alpha_row["transaction_cost_enabled"] is True


def test_build_readiness_summary_flags_missing_submission_artifacts(tmp_path: Path) -> None:
    _write_json(
        tmp_path / "output" / "library" / "beta" / "run_meta" / "20260316_latest.json",
        _run_meta_payload(
            run_id="20260316_latest",
            timestamp="2026-03-16T11:00:00",
            strategy_module="strategies.qualified.beta",
            engine="legacy",
            cost_enable=False,
            git_commit="",
            git_dirty=True,
            cum_return=0.15,
        ),
    )
    rows = collect_run_meta_rows(tmp_path)
    latest_rows = select_latest_strategy_runs(rows)

    summary = build_readiness_summary(
        run_meta_rows=rows,
        latest_rows=latest_rows,
        multi_strategy_rows=[],
        benchmark_summaries=[],
        ai_run_requests=[],
        perf_smoke_rows=[],
        check_rows=[],
    )

    assert summary["latest_strategy_count"] == 1
    assert summary["latest_cost_enabled_count"] == 0
    assert summary["latest_missing_git_count"] == 1
    assert summary["latest_git_dirty_count"] == 1
    assert any("缺少 output/multi_strategy/summary.csv" in item for item in summary["gaps"])
    assert any("缺少 AI benchmark 汇总" in item for item in summary["gaps"])
    assert any("均未开启 transaction_cost" in item for item in summary["gaps"])
    assert any("legacy 引擎" in item for item in summary["gaps"])


def test_collect_submission_rows_includes_submission_suite_run_meta(tmp_path: Path) -> None:
    _write_json(
        tmp_path / "output" / "submission_suite" / "20260316_150000" / "legacy_cost_on" / "artifacts" / "run_meta" / "20260316_suite.json",
        _run_meta_payload(
            run_id="20260316_suite",
            timestamp="2026-03-16T15:00:00",
            strategy_module="strategies.qualified.gamma",
            engine="broker",
            cost_enable=True,
            git_commit="fedcba",
            git_dirty=False,
            cum_return=0.42,
        ),
    )

    rows = collect_run_meta_rows(tmp_path)

    assert len(rows) == 1
    assert rows[0]["strategy_slug"] == "gamma"
    assert rows[0]["engine"] == "broker"
    assert rows[0]["transaction_cost_enabled"] is True
