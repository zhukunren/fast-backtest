from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from tools import v1_d4_schedule


def test_engine_pair_retries_both_releases_after_invalid_environment(tmp_path: Path) -> None:
    args = SimpleNamespace(repeat=1, warmup_runs=0)
    calls: list[tuple[str, Path]] = []

    def run_probe(_args, **kwargs):
        release = str(kwargs["release_name"])
        calls.append((release, Path(kwargs["output_root"])))
        first_attempt = len(calls) <= 2
        valid = not (first_attempt and release == "candidate")
        return {
            "measurement_environment_valid": valid,
            "system_cpu_during_probe": {"count": 2},
        }

    baseline, candidate = v1_d4_schedule.collect_engine_samples(
        args,
        engine_id="slot_broker",
        baseline_repo=tmp_path / "baseline",
        candidate_repo=tmp_path / "candidate",
        output_root=tmp_path / "evidence",
        run_probe=run_probe,
    )

    assert [release for release, _root in calls] == [
        "baseline",
        "candidate",
        "baseline",
        "candidate",
    ]
    assert baseline[0]["system_cpu_during_probe"]["pair_attempt"] == 2
    assert candidate[0]["system_cpu_during_probe"]["pair_attempt"] == 2
    assert "environment_retries" in calls[-1][1].parts
