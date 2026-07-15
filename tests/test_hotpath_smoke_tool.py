from __future__ import annotations

import json
from pathlib import Path

import pytest

import tools.hotpath_smoke as hotpath_smoke


pytestmark = pytest.mark.unit


def _report(
    cases: dict[str, float],
    *,
    rows: int = 20,
    repeat: int = 1,
) -> dict[str, object]:
    return {
        "schema_version": hotpath_smoke.HOTPATH_REPORT_SCHEMA_VERSION,
        "rows": rows,
        "repeat": repeat,
        "cases": {
            name: {"elapsed_ms": elapsed_ms}
            for name, elapsed_ms in cases.items()
        },
    }


def test_hotpath_smoke_runs_selected_local_cases() -> None:
    payload = hotpath_smoke.run_hotpath_cases(
        cases=("price_normalize", "price_slice"),
        rows=20,
        repeat=1,
    )

    assert payload["rows"] == 20
    assert payload["schema_version"] == hotpath_smoke.HOTPATH_REPORT_SCHEMA_VERSION
    assert set(payload["cases"]) == {"price_normalize", "price_slice"}
    assert payload["cases"]["price_normalize"]["result_rows"] == 20
    assert payload["cases"]["price_slice"]["result_rows"] > 0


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


def test_hotpath_smoke_rejects_non_positive_case_measurements() -> None:
    comparison = hotpath_smoke.compare_hotpath_baseline(
        _report({"price_slice": 1.0}),
        _report({"price_slice": 0.0}),
        tolerance_pct=50.0,
    )

    assert comparison["ok"] is False
    assert comparison["status"] == "invalid_measurement"
    assert comparison["failures"][0]["reason"] == "invalid_elapsed_ms"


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
            "--baseline",
            str(baseline_path),
        ]
    )

    assert rc == 1
    assert "status=invalid_baseline" in capsys.readouterr().out


def test_hotpath_smoke_main_fails_when_baseline_regresses(tmp_path: Path, capsys) -> None:
    baseline = _report({"price_slice": 0.000001})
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
            "--baseline",
            str(baseline_path),
            "--tolerance-pct",
            "1",
        ]
    )

    assert rc == 1
    assert "hotpath regression detected" in capsys.readouterr().out
