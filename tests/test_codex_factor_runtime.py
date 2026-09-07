from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "tools/codex_factor.py", *args],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


def test_codex_factor_check_and_evaluate_write_structured_artifacts(tmp_path: Path) -> None:
    checked = _run("check", "--module", "tests_support.factor_fixture")
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert json.loads(checked.stdout)["status"] == "Passed"
    panel = pd.DataFrame(
        [
            {"trade_date": "2024-01-01", "stock_code": "A", "close": 1.0, "volume": 10},
            {"trade_date": "2024-01-02", "stock_code": "A", "close": 1.1, "volume": 10},
            {"trade_date": "2024-01-03", "stock_code": "A", "close": 1.2, "volume": 10},
            {"trade_date": "2024-01-01", "stock_code": "B", "close": 1.0, "volume": 10},
            {"trade_date": "2024-01-02", "stock_code": "B", "close": 0.9, "volume": 10},
            {"trade_date": "2024-01-03", "stock_code": "B", "close": 0.8, "volume": 10},
        ]
    )
    panel_path = tmp_path / "panel.csv"
    panel.to_csv(panel_path, index=False)
    output = tmp_path / "factor-result"
    evaluated = _run(
        "evaluate",
        "--module",
        "tests_support.factor_fixture",
        "--panel",
        str(panel_path),
        "--output",
        str(output),
    )
    assert evaluated.returncode == 0, evaluated.stdout + evaluated.stderr
    payload = json.loads(evaluated.stdout)
    assert payload["status"] == "Diagnostic"
    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    assert summary["classification"] == "Diagnostic"
    assert summary["evidence"]["evidence_tier"] == "static_universe"
    assert (output / "run_contract.json").is_file()
    assert (output / "causality.json").is_file()


def test_codex_factor_report_round_trips_evaluation_directory(tmp_path: Path) -> None:
    panel = pd.DataFrame(
        [
            {"trade_date": "2024-01-01", "stock_code": "A", "close": 1.0},
            {"trade_date": "2024-01-02", "stock_code": "A", "close": 1.1},
            {"trade_date": "2024-01-03", "stock_code": "A", "close": 1.2},
            {"trade_date": "2024-01-01", "stock_code": "B", "close": 1.0},
            {"trade_date": "2024-01-02", "stock_code": "B", "close": 0.9},
            {"trade_date": "2024-01-03", "stock_code": "B", "close": 0.8},
        ]
    )
    panel_path = tmp_path / "panel.csv"
    panel.to_csv(panel_path, index=False)
    output = tmp_path / "factor-result"
    evaluated = _run(
        "evaluate",
        "--module",
        "tests_support.factor_fixture",
        "--panel",
        str(panel_path),
        "--output",
        str(output),
    )
    assert evaluated.returncode == 0, evaluated.stdout + evaluated.stderr

    reported = _run("report", str(output))
    assert reported.returncode == 0, reported.stdout + reported.stderr
    payload = json.loads(reported.stdout)
    assert payload["schema_version"] == "factor-research-report-v1"
    assert payload["total_factors"] == 1

    from web.domains.factors.generation import FactorGenerationStore

    snapshot = FactorGenerationStore(output).publish(
        "roundtrip-generation",
        output / "web_generation",
        activate=False,
    )
    assert snapshot.generation_id == "roundtrip-generation"


def test_codex_factor_evaluate_reports_invalid_as_structured_output(tmp_path: Path) -> None:
    panel_path = tmp_path / "invalid-panel.csv"
    pd.DataFrame(
        [{"trade_date": "2024-01-01", "stock_code": "A", "volume": 10}]
    ).to_csv(panel_path, index=False)
    output = tmp_path / "invalid-result"
    evaluated = _run(
        "evaluate",
        "--module",
        "tests_support.factor_fixture",
        "--panel",
        str(panel_path),
        "--output",
        str(output),
    )
    assert evaluated.returncode == 1
    payload = json.loads(evaluated.stdout)
    assert payload["status"] == "Invalid"
    assert payload["diagnostics"]
    assert json.loads((output / "summary.json").read_text(encoding="utf-8"))["status"] == "Invalid"


def test_codex_factor_evaluate_reports_source_config_mismatch_as_invalid(tmp_path: Path) -> None:
    config_path = tmp_path / "mismatch.ini"
    config_path.write_text(
        "[factor]\n"
        "name = fixture_factor\n"
        "source_file = factor_fixture.py\n"
        "horizons = 1\n"
        "quantiles = 2\n"
        "minimum_breadth = 2\n"
        "label_tail = 1\n"
        "direction = -1\n",
        encoding="utf-8",
    )
    panel_path = tmp_path / "panel.csv"
    pd.DataFrame(
        [
            {"trade_date": "2024-01-01", "stock_code": "A", "close": 1.0},
            {"trade_date": "2024-01-02", "stock_code": "A", "close": 1.1},
        ]
    ).to_csv(panel_path, index=False)
    output = tmp_path / "mismatch-result"
    evaluated = _run(
        "evaluate",
        "--module",
        "tests_support.factor_fixture",
        "--config",
        str(config_path),
        "--panel",
        str(panel_path),
        "--output",
        str(output),
    )
    assert evaluated.returncode == 1
    payload = json.loads(evaluated.stdout)
    assert payload["status"] == "Invalid"
    assert any("source/config mismatch" in diagnostic for diagnostic in payload["diagnostics"])
