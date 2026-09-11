from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

import tools.hotpath_smoke as hotpath_smoke


pytestmark = pytest.mark.unit


def _report(
    cases: dict[str, float],
    *,
    rows: int = 20,
    repeat: int = 1,
    benchmark_rounds: int = 1,
    warmup: int = 2,
    min_sample_ms: float = 1.0,
) -> dict[str, object]:
    case_results: dict[str, object] = {}
    for name, elapsed_ms in cases.items():
        calls = max(int(math.ceil(min_sample_ms / elapsed_ms)), 1) if elapsed_ms > 0 else 1
        batch_ms = elapsed_ms * calls if elapsed_ms > 0 else min_sample_ms
        case_results[name] = {
            "elapsed_ms": elapsed_ms,
            "samples_ms": [elapsed_ms] * repeat,
            "batch_elapsed_ms": [batch_ms] * repeat,
            "batch_process_cpu_ms": [batch_ms] * repeat,
            "batch_iterations": [calls] * repeat,
            "result_rows": rows,
        }
    return {
        "schema_version": hotpath_smoke.HOTPATH_REPORT_SCHEMA_VERSION,
        "rows": rows,
        "repeat": repeat,
        "benchmark_rounds": benchmark_rounds,
        "measurement_protocol": hotpath_smoke._measurement_protocol(
            warmup=warmup,
            min_sample_ms=min_sample_ms,
        ),
        "cases": case_results,
    }


def test_hotpath_smoke_canonical_update_aggregates_multiple_rounds(
    tmp_path: Path,
    monkeypatch,
) -> None:
    baseline_path = tmp_path / "canonical.json"
    out_path = tmp_path / "capture.json"
    reports = [
        _report(
            {case: value for case in hotpath_smoke.DEFAULT_CASES},
            rows=hotpath_smoke.DEFAULT_ROWS,
            repeat=hotpath_smoke.DEFAULT_REPEAT,
            warmup=hotpath_smoke.DEFAULT_WARMUP,
            min_sample_ms=hotpath_smoke.DEFAULT_MIN_SAMPLE_MS,
        )
        for value in (1.0, 3.0, 2.0)
    ]
    aggregate = hotpath_smoke._aggregate_benchmark_reports(reports)
    monkeypatch.setattr(hotpath_smoke, "DEFAULT_BASELINE_PATH", baseline_path)
    monkeypatch.setattr(
        hotpath_smoke,
        "run_hotpath_benchmark",
        lambda **_kwargs: aggregate,
    )

    rc = hotpath_smoke.main(["--update-baseline", "--json-out", str(out_path)])

    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    assert rc == 0
    assert baseline == json.loads(out_path.read_text(encoding="utf-8"))
    assert baseline["round_capture"]["rounds"] == 3
    assert all(result["elapsed_ms"] == 1.0 for result in baseline["cases"].values())


def test_hotpath_smoke_main_fails_closed_without_creating_missing_baseline(
    tmp_path: Path,
    capsys,
) -> None:
    baseline_path = tmp_path / "missing_baseline.json"

    rc = hotpath_smoke.main(
        [
            "--case",
            "price_slice",
            "--rows",
            "20",
            "--repeat",
            "1",
            "--rounds",
            "1",
            "--warmup",
            "0",
            "--min-sample-ms",
            "0.1",
            "--baseline",
            str(baseline_path),
        ]
    )

    assert rc == 1
    assert not baseline_path.exists()
    assert "status=missing_baseline" in capsys.readouterr().out


def test_hotpath_smoke_compares_case_level_baseline() -> None:
    payload = _report({"price_slice": 12.0})
    baseline = _report({"price_slice": 10.0})

    ok = hotpath_smoke.compare_hotpath_baseline(payload, baseline, tolerance_pct=25.0)
    failed = hotpath_smoke.compare_hotpath_baseline(payload, baseline, tolerance_pct=10.0)

    assert ok["ok"] is True
    assert failed["ok"] is False
    assert failed["failures"][0]["case"] == "price_slice"


def test_hotpath_smoke_rejects_missing_invalid_and_mismatched_baselines() -> None:
    payload = _report({"price_normalize": 2.0, "price_slice": 1.0})

    missing = hotpath_smoke.compare_hotpath_baseline(payload, None, tolerance_pct=50.0)
    invalid = hotpath_smoke.compare_hotpath_baseline(payload, {}, tolerance_pct=50.0)
    mismatched_cases = hotpath_smoke.compare_hotpath_baseline(
        payload,
        _report({"price_slice": 1.0}),
        tolerance_pct=50.0,
    )
    mismatched_parameters = hotpath_smoke.compare_hotpath_baseline(
        payload,
        _report({"price_normalize": 2.0, "price_slice": 1.0}, rows=21),
        tolerance_pct=50.0,
    )

    assert missing["ok"] is False
    assert missing["status"] == "missing_baseline"
    assert invalid["ok"] is False
    assert invalid["status"] == "invalid_baseline"
    assert mismatched_cases["ok"] is False
    assert mismatched_cases["status"] == "case_set_mismatch"
    assert mismatched_parameters["ok"] is False
    assert mismatched_parameters["status"] == "parameter_mismatch"


def test_hotpath_smoke_rejects_schema_v1_and_protocol_mismatch() -> None:
    payload = _report({"price_slice": 1.0})
    old_baseline = _report({"price_slice": 1.0})
    old_baseline["schema_version"] = 1
    different_protocol = _report({"price_slice": 1.0}, warmup=3)

    old = hotpath_smoke.compare_hotpath_baseline(payload, old_baseline, tolerance_pct=50.0)
    mismatch = hotpath_smoke.compare_hotpath_baseline(
        payload,
        different_protocol,
        tolerance_pct=50.0,
    )

    assert old["ok"] is False
    assert old["status"] == "invalid_baseline"
    assert old["failures"][0]["reason"] == "schema_version_mismatch"
    assert mismatch["ok"] is False
    assert mismatch["status"] == "protocol_mismatch"


def test_hotpath_smoke_rejects_non_numeric_protocol_duration() -> None:
    payload = _report({"price_slice": 1.0})
    payload["measurement_protocol"]["minimum_sample_ms"] = True

    comparison = hotpath_smoke.compare_hotpath_baseline(
        payload,
        _report({"price_slice": 1.0}),
        tolerance_pct=50.0,
    )

    assert comparison["ok"] is False
    assert comparison["status"] == "invalid_current"
    assert comparison["failures"][0]["reason"] == "invalid_measurement_protocol_parameters"


def test_hotpath_smoke_allows_zero_process_cpu_diagnostic() -> None:
    payload = _report({"price_slice": 1.0})
    payload["cases"]["price_slice"]["batch_process_cpu_ms"] = [0.0]

    comparison = hotpath_smoke.compare_hotpath_baseline(
        payload,
        payload,
        tolerance_pct=50.0,
    )

    assert comparison["ok"] is True


@pytest.mark.parametrize("value", [-1.0, float("nan"), "invalid"])
def test_hotpath_smoke_rejects_invalid_process_cpu_diagnostic(value: object) -> None:
    payload = _report({"price_slice": 1.0})
    payload["cases"]["price_slice"]["batch_process_cpu_ms"] = [value]

    comparison = hotpath_smoke.compare_hotpath_baseline(
        payload,
        _report({"price_slice": 1.0}),
        tolerance_pct=50.0,
    )

    assert comparison["ok"] is False
    assert comparison["status"] == "invalid_current"
    assert comparison["failures"][0]["reason"] == "invalid_case_measurement"


@pytest.mark.parametrize("field", ["batch_elapsed_ms", "batch_iterations", "samples_ms"])
def test_hotpath_smoke_rejects_inconsistent_batched_measurement(field: str) -> None:
    payload = _report({"price_slice": 1.0})
    payload["cases"]["price_slice"][field] = [0]

    comparison = hotpath_smoke.compare_hotpath_baseline(
        payload,
        _report({"price_slice": 1.0}),
        tolerance_pct=50.0,
    )

    assert comparison["ok"] is False
    assert comparison["status"] == "invalid_current"
    assert comparison["failures"][0]["reason"] == "invalid_case_measurement"


def test_hotpath_smoke_rejects_non_positive_case_measurements() -> None:
    comparison = hotpath_smoke.compare_hotpath_baseline(
        _report({"price_slice": 1.0}),
        _report({"price_slice": 0.0}),
        tolerance_pct=50.0,
    )

    assert comparison["ok"] is False
    assert comparison["status"] == "invalid_baseline"
    assert comparison["failures"][0]["reason"] == "invalid_case_measurement"


@pytest.mark.parametrize("tolerance_pct", [-1.0, float("nan"), float("inf")])
def test_hotpath_smoke_rejects_invalid_tolerance(tolerance_pct: float) -> None:
    comparison = hotpath_smoke.compare_hotpath_baseline(
        _report({"price_slice": 1.0}),
        _report({"price_slice": 1.0}),
        tolerance_pct=tolerance_pct,
    )

    assert comparison["ok"] is False
    assert comparison["status"] == "invalid_tolerance"


def test_hotpath_smoke_main_rejects_invalid_baseline_json(tmp_path: Path, capsys) -> None:
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text("{", encoding="utf-8")

    rc = hotpath_smoke.main(
        [
            "--case",
            "price_slice",
            "--rows",
            "20",
            "--repeat",
            "1",
            "--rounds",
            "1",
            "--warmup",
            "0",
            "--min-sample-ms",
            "0.1",
            "--baseline",
            str(baseline_path),
        ]
    )

    assert rc == 1
    assert "status=invalid_baseline" in capsys.readouterr().out


def test_hotpath_smoke_main_fails_when_baseline_regresses(tmp_path: Path, capsys) -> None:
    baseline = _report({"price_slice": 0.000001}, warmup=0, min_sample_ms=0.1)
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text(json.dumps(baseline), encoding="utf-8")

    rc = hotpath_smoke.main(
        [
            "--case",
            "price_slice",
            "--rows",
            "20",
            "--repeat",
            "1",
            "--rounds",
            "1",
            "--warmup",
            "0",
            "--min-sample-ms",
            "0.1",
            "--baseline",
            str(baseline_path),
            "--tolerance-pct",
            "1",
        ]
    )

    assert rc == 1
    assert "hotpath regression detected" in capsys.readouterr().out
