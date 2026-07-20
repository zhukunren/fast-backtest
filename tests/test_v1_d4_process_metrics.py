from __future__ import annotations

from tools import v1_d4_process


def test_system_cpu_summary_reports_nearest_rank_p95() -> None:
    summary = v1_d4_process._system_cpu_summary([30.0, 10.0, 20.0, 40.0])

    assert summary == {
        "count": 4,
        "mean_pct": 25.0,
        "median_pct": 25.0,
        "p95_pct": 40.0,
        "maximum_pct": 40.0,
    }


def test_system_cpu_summary_accepts_empty_sample_set() -> None:
    assert v1_d4_process._system_cpu_summary([]) == {"count": 0}


def test_system_cpu_environment_gate_is_fail_closed() -> None:
    assert v1_d4_process._system_cpu_environment_valid(
        {"count": 3, "mean_pct": 35.0, "p95_pct": 50.0}
    )
    assert not v1_d4_process._system_cpu_environment_valid(
        {"count": 3, "mean_pct": 35.1, "p95_pct": 40.0}
    )
    assert not v1_d4_process._system_cpu_environment_valid({"count": 0})
