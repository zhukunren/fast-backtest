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


def test_time_call_uses_wall_batches_and_records_process_cpu_diagnostics(monkeypatch) -> None:
    wall_clock_values = iter(
        [
            0,
            1_000_000,
            2_000_000,
            3_000_000,
            10_000_000,
            11_000_000,
            12_000_000,
            13_000_000,
        ]
    )
    cpu_clock_values = iter([0, 3_000_000, 10_000_000, 13_000_000])
    calls = 0

    def fake_call() -> list[int]:
        nonlocal calls
        calls += 1
        return [calls]

    monkeypatch.setattr(hotpath_smoke.time, "perf_counter_ns", lambda: next(wall_clock_values))
    monkeypatch.setattr(hotpath_smoke.time, "process_time_ns", lambda: next(cpu_clock_values))

    result = hotpath_smoke._time_call(
        fake_call,
        repeat=2,
        warmup=2,
        min_sample_ms=3.0,
    )

    assert calls == 8
    assert result["samples_ms"] == [1.0, 1.0]
    assert result["batch_elapsed_ms"] == [3.0, 3.0]
    assert result["batch_process_cpu_ms"] == [3.0, 3.0]
    assert result["batch_iterations"] == [3, 3]
    assert result["result_rows"] == 1


def test_baseline_capture_uses_per_case_minimum_round() -> None:
    reports = [
        _report({"price_normalize": 1.0, "price_slice": 3.0}),
        _report({"price_normalize": 3.0, "price_slice": 1.0}),
        _report({"price_normalize": 2.0, "price_slice": 2.0}),
    ]

    baseline = hotpath_smoke._aggregate_benchmark_reports(reports)

    assert baseline["cases"]["price_normalize"]["elapsed_ms"] == 1.0
    assert baseline["cases"]["price_slice"]["elapsed_ms"] == 1.0
    assert baseline["benchmark_rounds"] == 3
    assert baseline["round_capture"] == {
        "aggregation": "minimum_of_round_minima",
        "case_elapsed_ms": {
            "price_normalize": [1.0, 3.0, 2.0],
            "price_slice": [3.0, 1.0, 2.0],
        },
        "rounds": 3,
    }


def test_hotpath_smoke_rejects_tampered_round_capture() -> None:
    reports = [
        _report({"price_slice": value})
        for value in (1.0, 3.0, 2.0)
    ]
    baseline = hotpath_smoke._aggregate_benchmark_reports(reports)
    payload = json.loads(json.dumps(baseline))
    payload["round_capture"]["case_elapsed_ms"]["price_slice"][0] = 9.0

    comparison = hotpath_smoke.compare_hotpath_baseline(
        payload,
        baseline,
        tolerance_pct=50.0,
    )

    assert comparison["ok"] is False
    assert comparison["status"] == "invalid_current"
    assert comparison["failures"][0]["reason"] == "invalid_round_capture"


def test_hotpath_smoke_runs_selected_local_cases() -> None:
    payload = hotpath_smoke.run_hotpath_cases(
        cases=("price_normalize", "price_slice", "parquet_l2_roundtrip"),
        rows=20,
        repeat=1,
        warmup=1,
        min_sample_ms=0.1,
    )

    assert payload["rows"] == 20
    assert payload["schema_version"] == hotpath_smoke.HOTPATH_REPORT_SCHEMA_VERSION
    assert payload["benchmark_rounds"] == 1
    assert set(payload["cases"]) == {
        "parquet_l2_roundtrip",
        "price_normalize",
        "price_slice",
    }
    assert payload["measurement_protocol"]["warmup_calls"] == 1
    assert payload["measurement_protocol"]["minimum_sample_ms"] == 0.1
    assert payload["measurement_protocol"]["timer"] == "time.perf_counter_ns"
    assert payload["measurement_protocol"]["cyclic_gc"] == "collect_then_disable_per_batch"
    assert payload["cases"]["price_normalize"]["result_rows"] == 20
    assert payload["cases"]["price_slice"]["result_rows"] > 0
    assert payload["cases"]["price_slice"]["batch_elapsed_ms"][0] >= 0.1
    assert payload["cases"]["price_slice"]["batch_process_cpu_ms"][0] >= 0
    assert payload["cases"]["parquet_l2_roundtrip"]["result_rows"] == 20


def test_hotpath_smoke_main_writes_json_report_when_explicitly_updating_baseline(
    tmp_path: Path,
    capsys,
) -> None:
    out_path = tmp_path / "hotpath.json"
    baseline_path = tmp_path / "baseline.json"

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
            "--update-baseline",
            "--json-out",
            str(out_path),
        ]
    )

    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert rc == 0
    assert json.loads(baseline_path.read_text(encoding="utf-8")) == payload
    assert set(payload["cases"]) == {"price_slice"}
    assert "price_slice" in capsys.readouterr().out


def test_hotpath_smoke_quick_is_diagnostic_and_uses_reduced_protocol(tmp_path: Path, monkeypatch, capsys) -> None:
    baseline_path = tmp_path / "missing-baseline.json"
    out_path = tmp_path / "quick.json"
    seen: dict[str, object] = {}

    def _fake_benchmark(**kwargs):
        seen.update(kwargs)
        return _report(
            {"price_normalize": 1.0, "price_slice": 1.0},
            rows=500,
            repeat=1,
            benchmark_rounds=1,
            warmup=0,
            min_sample_ms=1.0,
        )

    monkeypatch.setattr(hotpath_smoke, "run_hotpath_benchmark", _fake_benchmark)

    rc = hotpath_smoke.main(
        [
            "--quick",
            "--case",
            "all",
            "--baseline",
            str(baseline_path),
            "--json-out",
            str(out_path),
        ]
    )

    assert rc == 0
    assert seen == {
        "cases": ("price_normalize", "price_slice"),
        "rows": 500,
        "repeat": 1,
        "warmup": 0,
        "min_sample_ms": 1.0,
        "benchmark_rounds": 1,
    }
    assert not baseline_path.exists()
    assert set(json.loads(out_path.read_text(encoding="utf-8"))["cases"]) == {"price_normalize", "price_slice"}
    assert "canonical hotpath baseline was not read or updated" in capsys.readouterr().out


def test_hotpath_smoke_quick_enforces_max_ms(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        hotpath_smoke,
        "run_hotpath_benchmark",
        lambda **_kwargs: _report(
            {"price_normalize": 1.0, "price_slice": 2.0},
            rows=500,
            repeat=1,
            benchmark_rounds=1,
            warmup=0,
            min_sample_ms=1.0,
        ),
    )

    rc = hotpath_smoke.main(["--quick", "--max-ms", "1.5"])

    assert rc == 1
    assert "hotpath case exceeded max_ms=1.5: ['price_slice']" in capsys.readouterr().out


def test_hotpath_smoke_main_rejects_json_output_aliasing_baseline(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    baseline_path = tmp_path / "baseline.json"
    original = '{"sentinel": true}'
    baseline_path.write_text(original, encoding="utf-8")
    monkeypatch.setattr(
        hotpath_smoke,
        "run_hotpath_benchmark",
        lambda **_kwargs: pytest.fail("benchmark must not run for an unsafe output path"),
    )

    rc = hotpath_smoke.main(
        [
            "--baseline",
            str(baseline_path),
            "--json-out",
            str(baseline_path),
        ]
    )

    assert rc == 2
    assert baseline_path.read_text(encoding="utf-8") == original
    assert "cannot overwrite baseline" in capsys.readouterr().out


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
