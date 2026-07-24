from __future__ import annotations

import json
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from tools import v1_d4_probe
from tools import v1_d4_process
from tools import v1_d4_protocol
from tools import v1_d4_release_evidence
from tools import v1_d4_schedule
from tools import v1_d4_stage_evidence
from tools import v1_d4_statistics


def _snapshot(*, engine: str = "broker", mode: str = "curve") -> dict[str, object]:
    return {
        "engine_id": engine,
        "mode": mode,
        "signal_stock_count": 2,
        "metrics": {
            "final_net_value": "1.0000000000",
            "max_drawdown": "0.0000000000",
        },
        "frames": {},
    }


def _missing_frame_deviation(name: str, *, candidate_rows: int = 0) -> dict[str, object]:
    return {
        "id": f"test-{name}",
        "closed": True,
        "engines": ["broker"],
        "match": {
            "kind": "frame_missing",
            "name": name,
            "baseline": False,
            "candidate": True,
        },
        "candidate_rows": candidate_rows,
    }


def test_frame_snapshot_uses_canonical_float_and_datetime_values() -> None:
    base = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2025-01-02"]),
            "value": [1.123456789041],
        }
    )
    within_rounding = base.copy()
    within_rounding["value"] = [1.123456789049]
    outside_rounding = base.copy()
    outside_rounding["value"] = [1.12345678915]

    base_snapshot = v1_d4_protocol.frame_snapshot(base)

    assert base_snapshot["sha256"] == v1_d4_protocol.frame_snapshot(within_rounding)["sha256"]
    assert base_snapshot["sha256"] != v1_d4_protocol.frame_snapshot(outside_rounding)["sha256"]


def test_unregistered_missing_frame_difference_fails_closed() -> None:
    baseline = _snapshot()
    candidate = _snapshot()
    candidate["frames"] = {"execution.risk_fills": v1_d4_protocol.frame_snapshot(pd.DataFrame())}

    comparison = v1_d4_protocol.compare_release_snapshots(
        baseline,
        candidate,
        deviations=(),
    )

    assert comparison["ok"] is False
    assert comparison["failures"][0]["name"] == "execution.risk_fills"


def test_registered_empty_frame_difference_is_exact() -> None:
    baseline = _snapshot()
    candidate = _snapshot()
    candidate["frames"] = {"execution.risk_fills": v1_d4_protocol.frame_snapshot(pd.DataFrame())}
    deviation = _missing_frame_deviation("execution.risk_fills")

    approved = v1_d4_protocol.compare_release_snapshots(
        baseline,
        candidate,
        deviations=(deviation,),
    )

    candidate["frames"] = {
        "execution.risk_fills": v1_d4_protocol.frame_snapshot(pd.DataFrame({"qty": [100]}))
    }
    rejected = v1_d4_protocol.compare_release_snapshots(
        baseline,
        candidate,
        deviations=(deviation,),
    )

    assert approved["ok"] is True
    assert approved["approved_deviations"] == ["test-execution.risk_fills"]
    assert rejected["ok"] is False


def test_fixed_mode_difference_requires_exact_ledger_match() -> None:
    baseline = _snapshot(engine="fixed_rebalance", mode="fixed_rebalance")
    candidate = _snapshot(engine="fixed_rebalance", mode="curve")
    deviation = {
        "id": "fixed-mode",
        "closed": True,
        "engines": ["fixed_rebalance"],
        "match": {
            "kind": "scalar",
            "name": "mode",
            "baseline": "fixed_rebalance",
            "candidate": "curve",
        },
    }

    comparison = v1_d4_protocol.compare_release_snapshots(
        baseline,
        candidate,
        deviations=(deviation,),
    )

    assert comparison["ok"] is True
    assert comparison["approved_deviations"] == ["fixed-mode"]


def test_fixed_local_prices_are_sorted_and_release_isolated(tmp_path: Path) -> None:
    panel = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2025-01-03", "2025-01-02", "2025-01-02"]),
            "stock_code": ["300001.SZ", "300001.SZ", "300002.SZ"],
            "open": [2.0, 1.0, 3.0],
            "high": [2.1, 1.1, 3.1],
            "low": [1.9, 0.9, 2.9],
            "close": [2.0, 1.0, 3.0],
            "volume": [20.0, 10.0, 30.0],
        }
    )
    args = SimpleNamespace(
        run_output_root=str(tmp_path / "release"),
        stock_codes="300002.SZ,300001.SZ",
    )

    frames = v1_d4_probe._prepare_fixed_local_prices(args, panel)

    assert list(frames) == ["300001.SZ", "300002.SZ"]
    assert frames["300001.SZ"]["trade_date"].is_monotonic_increasing
    assert (tmp_path / "release" / "local_data" / "prices" / "300001.SZ.csv").is_file()


def test_current_runner_import_error_does_not_trigger_legacy_fallback(monkeypatch) -> None:
    orchestration = import_module("backtest.orchestration")
    import core.execution_policy
    import core.strategy_spec
    import runtime_lifecycle.reset
    import strategies

    def fail_current_runner(*_args, **_kwargs):
        raise ImportError("runtime dependency failed")

    strategy = SimpleNamespace(trade_function=object())
    monkeypatch.setattr(orchestration, "run_backtest", fail_current_runner)
    monkeypatch.setattr(core.execution_policy, "get_execution_policy", lambda _cfg: object())
    monkeypatch.setattr(core.strategy_spec, "get_strategy_risk_config", lambda **_kwargs: object())
    monkeypatch.setattr(core.strategy_spec, "get_strategy_spec", lambda **_kwargs: object())
    monkeypatch.setattr(runtime_lifecycle.reset, "reset_runtime_state", lambda **_kwargs: None)
    monkeypatch.setattr(strategies, "load_strategy", lambda _module: strategy)

    args = SimpleNamespace(
        engine="broker",
        end_date="2025-01-31",
        release_name="candidate",
        start_date="2025-01-02",
        stock_codes="300001.SZ",
    )
    cfg = SimpleNamespace(strategy=SimpleNamespace(module="strategy.test"))

    with pytest.raises(ImportError, match="runtime dependency failed"):
        v1_d4_probe._run_backtest(args, cfg=cfg)


def test_default_deviation_ledger_covers_explicit_empty_ledgers() -> None:
    path = Path("docs/architecture/V1_D4_DEVIATION_LEDGER_2026-07-15.json")
    entries = v1_d4_protocol.load_deviation_ledger(path)
    by_id = {str(entry["id"]): entry for entry in entries}

    assert set(by_id) >= {"S0-ART-002", "S0-ART-003", "S0-ART-004"}
    assert by_id["S0-ART-003"]["candidate_rows"] == 0
    assert by_id["S0-ART-004"]["candidate_rows"] == 0


def test_release_evidence_defaults_cover_all_five_engines() -> None:
    args = v1_d4_release_evidence.build_arg_parser().parse_args([])

    assert tuple(args.engines.split(",")) == v1_d4_release_evidence.ENGINE_IDS
    assert args.repeat == 16
    assert args.measurement_iterations == 3
    assert args.internal_warmup_iterations == 1
    assert args.cpu_affinity_index == -1
    assert args.warmup_runs == 1
    assert args.exploratory is False
    assert args.time_tolerance_pct == 2.0
    assert args.rss_tolerance_pct == 5.0
    assert (args.start_date, args.end_date) == ("20240102", "20251231")
    assert json.loads(args.fixed_weights) == {
        code: 0.05 for code in v1_d4_release_evidence.DEFAULT_STOCK_CODES
    }


def test_exact_paired_median_interval_meets_formal_coverage() -> None:
    interval = v1_d4_statistics.median_order_statistic_ci(
        [float(index) for index in range(1, 16)]
    )

    assert interval["available"] is True
    assert interval["order_statistic_k"] == 4
    assert interval["lower"] == 4.0
    assert interval["upper"] == 12.0
    assert float(interval["coverage"]) >= 0.95


@pytest.mark.parametrize(
    ("candidate", "expected"),
    [
        ([1.0] * 15, "passed"),
        ([1.0] * 7 + [1.02] + [1.04] * 7, "inconclusive"),
        ([1.03] * 15, "failed"),
    ],
)
def test_formal_time_comparison_is_fail_closed(
    candidate: list[float],
    expected: str,
) -> None:
    comparison = v1_d4_statistics.time_comparison(
        [1.0] * 15,
        candidate,
        tolerance_pct=2.0,
    )

    assert comparison["status"] == expected
    assert comparison["ok"] is (expected == "passed")


def test_trimmed_mean_drops_one_fastest_and_slowest_sample() -> None:
    summary = v1_d4_statistics.sample_summary([0.5, *([1.0] * 13), 2.0])

    assert summary["median"] == 1.0
    assert summary["trimmed_mean"] == 1.0


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("repeat", 14, "at least 15 pairs"),
        ("warmup_runs", 0, "at least one discarded warmup"),
        ("measurement_iterations", 2, "at least three iterations"),
        ("internal_warmup_iterations", 0, "in-process warmup"),
        ("time_tolerance_pct", 2.01, "cannot exceed 2%"),
        ("rss_tolerance_pct", 5.01, "cannot exceed 5%"),
    ],
)
def test_formal_schedule_rejects_weakened_protocol(
    field: str,
    value: object,
    message: str,
) -> None:
    args = v1_d4_release_evidence.build_arg_parser().parse_args([])
    setattr(args, field, value)

    with pytest.raises(ValueError, match=message):
        v1_d4_schedule.validate_protocol_args(
            args,
            v1_d4_release_evidence.ENGINE_IDS,
            supported_engines=v1_d4_release_evidence.ENGINE_IDS,
        )


def test_formal_iteration_plan_scales_short_engines() -> None:
    assert v1_d4_schedule.measurement_iterations_for_engine(3, "legacy") == 3
    assert v1_d4_schedule.measurement_iterations_for_engine(3, "slot") == 6
    assert v1_d4_schedule.measurement_iterations_for_engine(3, "slot_broker") == 6
    assert v1_d4_schedule.measurement_iterations_for_engine(3, "broker") == 3
    assert v1_d4_schedule.measurement_iterations_for_engine(3, "fixed_rebalance") == 12


def test_cpu_affinity_index_resolves_against_available_process_cpus() -> None:
    assert v1_d4_process._resolve_cpu_affinity([2, 4, 6], -1) == 6
    assert v1_d4_process._resolve_cpu_affinity([2, 4, 6], 1) == 4
    with pytest.raises(ValueError, match="out of range"):
        v1_d4_process._resolve_cpu_affinity([2, 4, 6], 3)


def _stage_samples(*, decision: float, engine: float = 1.0) -> list[dict[str, object]]:
    return [
        {
            "profile": {
                "stage_comparable": True,
                "logical_stages_sec": {
                    "decision_build": decision,
                    "engine_and_result_projection": engine,
                    "artifact_projection": 0.1,
                },
            }
        }
        for _ in range(15)
    ]


def test_fixed_decision_is_reported_but_not_gated_against_missing_legacy_boundary() -> None:
    comparison = v1_d4_stage_evidence.compare_stage_profiles(
        SimpleNamespace(time_tolerance_pct=2.0),
        engine_id="fixed_rebalance",
        baseline_samples=_stage_samples(decision=1.0),
        candidate_samples=_stage_samples(decision=1.03),
    )

    assert comparison["decision_build"]["status"] == "failed"
    assert comparison["decision_build"]["gated"] is False
    assert comparison["ok"] is True


def test_signal_decision_remains_a_hard_two_percent_gate() -> None:
    comparison = v1_d4_stage_evidence.compare_stage_profiles(
        SimpleNamespace(time_tolerance_pct=2.0),
        engine_id="slot",
        baseline_samples=_stage_samples(decision=1.0),
        candidate_samples=_stage_samples(decision=1.03),
    )

    assert comparison["decision_build"]["gated"] is True
    assert comparison["ok"] is False
