from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]


def _run(*args: str, entry: tuple[str, ...] = ("tools/codex_factor.py",)) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, *entry, *args], cwd=ROOT, check=False, capture_output=True, encoding="utf-8")


@pytest.mark.parametrize("entry", ["tools/codex_factor.py", "projects.factor_research"])
def test_factor_cli_uses_checkout_without_editable_or_plot_extra(entry: str) -> None:
    script = """
import builtins
import runpy
import sys
from pathlib import Path

entry = sys.argv[1]
sys.path.extend(sys.argv[2:])
sys.argv = [entry, "--help"]

original_import = builtins.__import__

def without_matplotlib(name, *args, **kwargs):
    if name.partition(".")[0] == "matplotlib":
        raise ModuleNotFoundError(name)
    return original_import(name, *args, **kwargs)

builtins.__import__ = without_matplotlib
try:
    if entry.endswith(".py"):
        runpy.run_path(entry, run_name="__main__")
    else:
        sys.path.insert(0, str(Path.cwd()))
        runpy.run_module(entry, run_name="__main__")
except SystemExit as exc:
    assert exc.code == 0, exc
else:
    raise AssertionError("CLI must exit after displaying help")

import factor_runtime
from factor_runtime import FactorEvaluator, plot_ic_time_series
assert Path(factor_runtime.__file__).resolve().parent == Path.cwd() / "projects/factor_research/src/factor_runtime"
assert callable(FactorEvaluator) and callable(plot_ic_time_series)
"""
    dependencies = [path for path in sys.path if Path(path).name in {"site-packages", "dist-packages"}]
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-X", "utf8", "-c", script, entry, *dependencies],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr


def test_codex_factor_check_and_evaluate_write_structured_artifacts(tmp_path: Path) -> None:
    checked = _run("check", "--module", "tests.support.factor_fixture")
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
    panel.assign(open=1.0).to_csv(panel_path, index=False)
    output = tmp_path / "factor-result"
    evaluated = _run(
        "evaluate", "--module", "tests.support.factor_fixture", "--panel", str(panel_path), "--output", str(output)
    )
    assert evaluated.returncode == 0, evaluated.stdout + evaluated.stderr
    payload = json.loads(evaluated.stdout)
    assert payload["status"] == "Diagnostic"
    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    assert summary["classification"] == "Diagnostic"
    assert summary["evidence"]["evidence_tier"] == "static_universe"
    assert (output / "run_contract.json").is_file()
    assert (output / "causality.json").is_file()
    layers = json.loads((output / "layer_returns.json").read_text(encoding="utf-8"))
    assert layers["analysis"]["schema_version"] == "factor-layer-analysis-v1"
    assert layers["analysis"]["horizons"][0]["long_short"]["label"].startswith("Q1 minus QN")
    decay = json.loads((output / "horizon_decay.json").read_text(encoding="utf-8"))
    assert decay["summary"]["reference_horizon"] == 1
    assert (
        decay["horizons"][0]["rank_ic_delta_from_reference"] is None
        or decay["horizons"][0]["rank_ic_delta_from_reference"] == 0
    )
    from factor_runtime.reporting import load_factor_result

    loaded = load_factor_result(output)
    assert loaded.layer_analysis["schema_version"] == "factor-layer-analysis-v1"
    assert loaded.horizon_decay["summary"]["reference_horizon"] == 1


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
    panel.assign(open=1.0).to_csv(panel_path, index=False)
    output = tmp_path / "factor-result"
    evaluated = _run(
        "evaluate", "--module", "tests.support.factor_fixture", "--panel", str(panel_path), "--output", str(output)
    )
    assert evaluated.returncode == 0, evaluated.stdout + evaluated.stderr

    reported = _run("report", str(output))
    assert reported.returncode == 0, reported.stdout + reported.stderr
    payload = json.loads(reported.stdout)
    assert payload["schema_version"] == "factor-research-report-v1"
    assert payload["total_factors"] == 1

    from web.domains.factors.generation import FactorGenerationStore

    snapshot = FactorGenerationStore(output).publish("roundtrip-generation", output / "web_generation", activate=False)
    assert snapshot.generation_id == "roundtrip-generation"


def test_factor_research_m5_matches_legacy_entry(tmp_path: Path) -> None:
    from web.domains.factors.generation import FACTOR_WEB_ARTIFACT_SPECS, FactorGenerationStore, read_factor_artifact

    days = pd.bdate_range("2025-03-24", periods=40)
    panel, calendar = tmp_path / "panel.csv", tmp_path / "calendar.csv"
    pd.DataFrame(
        [
            {
                "trade_date": day,
                "stock_code": f"{300001 + stock}.SZ",
                "open": 10 + stock,
                "close": 10 + stock + ((position + 1) * (stock + 2) % 17) * 0.1,
            }
            for position, day in enumerate(days)
            for stock in range(6)
        ]
    ).to_csv(panel, index=False)
    pd.DataFrame({"trade_date": days}).to_csv(calendar, index=False)
    factor_args = ("--module", "web/factor_library/m5/factor.py", "--config", "web/factor_library/m5/config.ini")

    checks = []
    evaluations = []
    snapshots = []
    entries = {"legacy": ("tools/codex_factor.py",), "project": ("-m", "projects.factor_research")}
    for name, entry in entries.items():
        output = tmp_path / name
        checked = _run("check", *factor_args, entry=entry)
        assert checked.returncode == 0, checked.stdout + checked.stderr
        checks.append(json.loads(checked.stdout))
        evaluated = _run(
            "evaluate",
            *factor_args,
            "--panel",
            str(panel),
            "--calendar",
            str(calendar),
            "--output",
            str(output),
            entry=entry,
        )
        assert evaluated.returncode == 0, evaluated.stdout + evaluated.stderr
        evaluations.append(json.loads(evaluated.stdout))
        reported = _run("report", str(output), "--output", str(output / "report.json"), entry=entry)
        assert reported.returncode == 0, reported.stdout + reported.stderr
        store = FactorGenerationStore(tmp_path / "web" / name)
        store.publish("entry-parity", output / "web_generation", activate=False)
        snapshots.append(store.resolve("entry-parity"))

    assert checks[0] == checks[1] and checks[1]["status"] == "Passed"
    legacy_result, project_result = evaluations
    assert legacy_result["status"] == project_result["status"] == "Diagnostic"
    assert legacy_result["run_contract_hash"] == project_result["run_contract_hash"]
    assert legacy_result["metrics"] == project_result["metrics"]
    assert [metric["horizon"] for metric in project_result["metrics"]] == [1, 5, 10, 20]
    assert all(metric["mean_rank_ic"] is not None for metric in project_result["metrics"])
    assert (tmp_path / "legacy" / "report.json").read_bytes() == (tmp_path / "project" / "report.json").read_bytes()

    for spec in sorted(FACTOR_WEB_ARTIFACT_SPECS, key=lambda spec: spec.filename.casefold()):
        filename = spec.filename
        if filename == "meta.json":
            legacy, project = (read_factor_artifact(snapshot, filename) for snapshot in snapshots)
            assert legacy.pop("generated_at")
            assert project.pop("generated_at")
            assert legacy == project
        else:
            legacy, project = (snapshot.artifact_path(filename) for snapshot in snapshots)
            assert legacy.read_bytes() == project.read_bytes(), filename
    assert read_factor_artifact(snapshots[1], "causality.json")["status"] == "passed"


def test_codex_factor_evaluate_reports_invalid_as_structured_output(tmp_path: Path) -> None:
    panel_path = tmp_path / "invalid-panel.csv"
    pd.DataFrame([{"trade_date": "2024-01-01", "stock_code": "A", "volume": 10}]).to_csv(panel_path, index=False)
    output = tmp_path / "invalid-result"
    evaluated = _run(
        "evaluate", "--module", "tests.support.factor_fixture", "--panel", str(panel_path), "--output", str(output)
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
        "tests.support.factor_fixture",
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


def test_factor_panel_preserves_codes_and_compact_dates(tmp_path: Path) -> None:
    from factor_runtime.input import read_factor_panel

    path = tmp_path / "panel.csv"
    path.write_text("trade_date,stock_code,close\n20240103,000001,2\n20240102,000001,1\n", encoding="utf-8")
    frame = read_factor_panel(path)
    assert frame["stock_code"].tolist() == ["000001", "000001"]
    assert frame["trade_date"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-02", "2024-01-03"]


@pytest.mark.parametrize(
    "rows,diagnostic",
    [
        ("20240102,,1\n", "stock_code"),
        (",000001,1\n", "trade dates"),
        ("20240102,000001,1\n20240102,000001,2\n", "duplicate"),
        ("20240102,000001,-1\n", "close"),
    ],
)
def test_factor_panel_rejects_invalid_keys_and_quotes(tmp_path: Path, rows: str, diagnostic: str) -> None:
    from factor_runtime.input import read_factor_panel

    path = tmp_path / "panel.csv"
    path.write_text("trade_date,stock_code,close\n" + rows, encoding="utf-8")
    with pytest.raises(ValueError, match=diagnostic):
        read_factor_panel(path)


@pytest.mark.parametrize("extension", ["csv", "parquet"])
def test_factor_calendar_uses_date_column_and_open_days(tmp_path: Path, extension: str) -> None:
    from factor_runtime.input import read_factor_calendar

    path = tmp_path / f"calendar.{extension}"
    frame = pd.DataFrame({"exchange": ["SSE"] * 3, "cal_date": [20240106, 20240105, 20240108], "is_open": [0, 1, 1]})
    if extension == "csv":
        frame.to_csv(path, index=False)
    else:
        frame.to_parquet(path, index=False)
    assert read_factor_calendar(path) == [pd.Timestamp("2024-01-05"), pd.Timestamp("2024-01-08")]


def test_evaluate_respects_calendar_gap_and_rejects_missing_calendar(tmp_path: Path) -> None:
    panel_path = tmp_path / "panel.csv"
    pd.DataFrame(
        [
            {"trade_date": date, "stock_code": code, "open": value * 0.95, "close": value}
            for code, value in (("000001", 1.0), ("000002", 2.0))
            for date in ("2024-01-01", "2024-01-02", "2024-01-04")
        ]
    ).to_csv(panel_path, index=False)
    calendar_path = tmp_path / "calendar.csv"
    pd.DataFrame(
        {"exchange": ["SSE"] * 4, "cal_date": [20240101, 20240102, 20240103, 20240104], "is_open": [1] * 4}
    ).to_csv(calendar_path, index=False)
    output = tmp_path / "result"
    command = (
        "evaluate",
        "--module",
        "tests.support.factor_fixture",
        "--panel",
        str(panel_path),
        "--output",
        str(output),
    )
    evaluated = _run(*command, "--calendar", str(calendar_path))
    assert evaluated.returncode == 0, evaluated.stdout + evaluated.stderr
    records = json.loads((output / "daily_ic.json").read_text())["records"]
    jan2 = next(record for record in records if record["trade_date"] == "2024-01-02")
    assert jan2["count"] == 0
    missing = _run(*command, "--calendar", str(tmp_path / "missing.parquet"))
    assert missing.returncode == 1
    assert json.loads(missing.stdout)["status"] == "Invalid"
    report = _run("report", str(output))
    assert report.returncode == 1
    assert "old artifacts" in json.loads(report.stdout)["message"]
    from web.domains.factors.generation import FactorGenerationStore
    from web.shared.generations import GenerationError

    with pytest.raises(GenerationError, match="completed"):
        FactorGenerationStore(output).publish("failed-attempt", output / "web_generation", activate=False)
