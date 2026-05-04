from __future__ import annotations

import json
from pathlib import Path

import pytest

import tools.hotpath_smoke as hotpath_smoke


pytestmark = pytest.mark.unit


def test_hotpath_smoke_runs_selected_local_cases() -> None:
    payload = hotpath_smoke.run_hotpath_cases(
        cases=("price_normalize", "price_slice"),
        rows=20,
        repeat=1,
    )

    assert payload["rows"] == 20
    assert set(payload["cases"]) == {"price_normalize", "price_slice"}
    assert payload["cases"]["price_normalize"]["result_rows"] == 20
    assert payload["cases"]["price_slice"]["result_rows"] > 0


def test_hotpath_smoke_main_writes_json_report(tmp_path: Path, capsys) -> None:
    out_path = tmp_path / "hotpath.json"

    rc = hotpath_smoke.main(
        [
            "--case",
            "price_slice",
            "--rows",
            "20",
            "--repeat",
            "1",
            "--baseline",
            str(tmp_path / "missing_baseline.json"),
            "--json-out",
            str(out_path),
        ]
    )

    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert rc == 0
    assert set(payload["cases"]) == {"price_slice"}
    assert "price_slice" in capsys.readouterr().out


def test_hotpath_smoke_compares_case_level_baseline() -> None:
    payload = {"cases": {"price_slice": {"elapsed_ms": 12.0}}}
    baseline = {"cases": {"price_slice": {"elapsed_ms": 10.0}}}

    ok = hotpath_smoke.compare_hotpath_baseline(payload, baseline, tolerance_pct=25.0)
    failed = hotpath_smoke.compare_hotpath_baseline(payload, baseline, tolerance_pct=10.0)

    assert ok["ok"] is True
    assert failed["ok"] is False
    assert failed["failures"][0]["case"] == "price_slice"


def test_hotpath_smoke_main_fails_when_baseline_regresses(tmp_path: Path, capsys) -> None:
    baseline = {
        "cases": {
            "price_slice": {
                "elapsed_ms": 0.000001,
            }
        }
    }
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
