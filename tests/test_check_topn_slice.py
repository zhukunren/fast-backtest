from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from tools.check_topn_slice import (
    _build_slice,
    _candidate_default_paths,
    _resolve_input_path,
    build_slice_report,
    main,
)


ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.unit


def test_build_slice_sorts_by_score_desc_then_stock_code(tmp_path):
    path = tmp_path / "merged_signals.csv"
    pd.DataFrame(
        {
            "trade_date": ["2025-05-13", "2025-05-13", "2025-05-13"],
            "stock_code": ["300002.SZ", "300001.SZ", "300003.SZ"],
            "score": [0.5, 0.8, 0.8],
        }
    ).to_csv(path, index=False)

    slice_df, nearest_df = _build_slice(path, "2025-05-13")

    assert nearest_df.iloc[0].to_dict() == {"trade_date": "2025-05-13", "rows": 3}
    assert slice_df["stock_code"].tolist() == ["300001.SZ", "300003.SZ", "300002.SZ"]


def test_build_slice_returns_nearest_populated_dates_when_target_missing(tmp_path):
    path = tmp_path / "merged_signals.csv"
    pd.DataFrame(
        {
            "trade_date": ["2025-05-13", "2025-05-19", "2025-05-09"],
            "stock_code": ["300001.SZ", "300002.SZ", "300003.SZ"],
            "score": [1.0, 0.9, 0.8],
        }
    ).to_csv(path, index=False)

    slice_df, nearest_df = _build_slice(path, "2025-05-16")

    assert slice_df.empty
    assert nearest_df["trade_date"].tolist()[:3] == ["2025-05-13", "2025-05-19", "2025-05-09"]
    assert nearest_df["rows"].tolist()[:3] == [1, 1, 1]


def test_resolve_input_path_prefers_existing_auto_resolved_candidate(tmp_path, monkeypatch):
    current_path = tmp_path / "output" / "pipeline" / "signal_data" / "merged_signals.csv"
    legacy_path = tmp_path / "output" / "signal_data" / "merged_signals.csv"
    current_path.parent.mkdir(parents=True, exist_ok=True)
    current_path.write_text("trade_date,stock_code\n", encoding="utf-8")

    monkeypatch.setattr(
        "tools.check_topn_slice._candidate_default_paths",
        lambda: [current_path, legacy_path],
    )

    assert _resolve_input_path(None) == current_path


def test_resolve_input_path_preserves_explicit_arg(tmp_path):
    explicit_path = tmp_path / "custom" / "merged_signals.csv"

    assert _resolve_input_path(str(explicit_path)) == explicit_path


def test_resolve_input_path_uses_compare_results_fallback_when_primary_missing(tmp_path, monkeypatch):
    missing_primary = tmp_path / "output" / "pipeline" / "signal_data" / "merged_signals.csv"
    compare_current = tmp_path / "output" / "_compare_results" / "current" / "merged_signals.csv"
    compare_current.parent.mkdir(parents=True, exist_ok=True)
    compare_current.write_text("trade_date,stock_code\n", encoding="utf-8")

    monkeypatch.setattr(
        "tools.check_topn_slice._candidate_default_paths",
        lambda: [missing_primary, compare_current],
    )

    assert _resolve_input_path(None) == compare_current


def test_default_paths_discover_sorted_multi_strategy_comparison_outputs(
    tmp_path,
    monkeypatch,
):
    first = (
        tmp_path
        / "output"
        / "tools"
        / "a_compare"
        / "current"
        / "strategies"
        / "z_strategy"
        / "signal_data"
        / "merged_signals.csv"
    )
    second = (
        tmp_path
        / "output"
        / "tools"
        / "z_compare"
        / "current"
        / "strategies"
        / "a_strategy"
        / "signal_data"
        / "merged_signals.csv"
    )
    for path in (second, first):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("trade_date,stock_code\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    discovered = [
        path
        for path in _candidate_default_paths()
        if path.parts[:2] == ("output", "tools")
    ]

    assert discovered == [first.relative_to(tmp_path), second.relative_to(tmp_path)]


def test_default_paths_discover_sorted_agent_strategy_run_outputs(tmp_path, monkeypatch):
    first = tmp_path / "output" / "agent_strategy_runs" / "a_run" / "runtime" / "signal_data" / "merged_signals.csv"
    second = tmp_path / "output" / "agent_strategy_runs" / "B_run" / "runtime" / "signal_data" / "merged_signals.csv"
    for path in (second, first):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("trade_date,stock_code\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    discovered = [
        path
        for path in _candidate_default_paths()
        if path.parts[:2] == ("output", "agent_strategy_runs")
    ]

    assert discovered == [first.relative_to(tmp_path), second.relative_to(tmp_path)]


def test_resolve_input_path_reports_all_auto_candidates_when_missing(tmp_path, monkeypatch):
    missing_primary = tmp_path / "output" / "pipeline" / "signal_data" / "merged_signals.csv"
    missing_compare = tmp_path / "output" / "_compare_results" / "current" / "merged_signals.csv"

    monkeypatch.setattr(
        "tools.check_topn_slice._candidate_default_paths",
        lambda: [missing_primary, missing_compare],
    )

    with pytest.raises(FileNotFoundError) as excinfo:
        _resolve_input_path(None)

    message = str(excinfo.value)
    assert "searched:" in message
    assert str(missing_primary) in message
    assert str(missing_compare) in message


def test_build_slice_report_returns_structured_payload(tmp_path):
    path = tmp_path / "merged_signals.csv"
    pd.DataFrame(
        {
            "trade_date": ["2025-05-16", "2025-05-16"],
            "stock_code": ["300001.SZ", "300002.SZ"],
            "score": [0.9, 0.8],
        }
    ).to_csv(path, index=False)

    payload = build_slice_report(path, "2025-05-16", top=1)

    assert payload["ok"] is True
    assert payload["status"] == "topn_slice_ok"
    assert payload["schema_version"] == 1
    assert payload["trade_date"] == "2025-05-16"
    assert payload["top"] == 1
    assert payload["input_path"] == str(path.resolve())
    assert payload["input_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert payload["input_size_bytes"] == path.stat().st_size
    assert payload["rows"] == 2
    assert payload["preview"][0]["stock_code"] == "300001.SZ"


def test_build_slice_report_marks_fewer_than_requested_top_as_incomplete(tmp_path):
    path = tmp_path / "merged_signals.csv"
    expected = [
        "300132.SZ",
        "300886.SZ",
        "301559.SZ",
        "301057.SZ",
        "688295.SH",
        "300778.SZ",
        "301213.SZ",
        "300879.SZ",
        "300494.SZ",
    ]
    pd.DataFrame(
        {
            "trade_date": ["2025-05-16"] * len(expected),
            "stock_code": expected,
            "score": list(range(len(expected), 0, -1)),
        }
    ).to_csv(path, index=False)

    payload = build_slice_report(path, "2025-05-16", top=10)

    assert payload["ok"] is False
    assert payload["status"] == "topn_slice_incomplete"
    assert payload["rows"] == 9
    assert payload["top"] == 10
    assert [row["stock_code"] for row in payload["preview"]] == expected


def test_build_slice_report_distinguishes_missing_from_incomplete(tmp_path):
    path = tmp_path / "merged_signals.csv"
    pd.DataFrame(
        {
            "trade_date": ["2025-05-15"],
            "stock_code": ["300001.SZ"],
            "score": [0.9],
        }
    ).to_csv(path, index=False)

    payload = build_slice_report(path, "2025-05-16", top=10)

    assert payload["ok"] is False
    assert payload["status"] == "topn_slice_missing"
    assert payload["rows"] == 0
    assert payload["preview"] == []


def test_main_can_write_json_report(tmp_path, monkeypatch):
    path = tmp_path / "merged_signals.csv"
    json_out = tmp_path / "topn_slice.json"
    pd.DataFrame(
        {
            "trade_date": ["2025-05-16"],
            "stock_code": ["300001.SZ"],
            "score": [0.9],
        }
    ).to_csv(path, index=False)

    monkeypatch.setattr(
        "sys.argv",
        [
            "check_topn_slice.py",
            "--date",
            "2025-05-16",
            "--path",
            str(path),
            "--top",
            "1",
            "--json-out",
            str(json_out),
        ],
    )

    rc = main()

    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert rc == 0
    assert payload["ok"] is True
    assert payload["status"] == "topn_slice_ok"
    assert payload["top"] == 1
    assert payload["input_path"] == str(path.resolve())
    assert payload["input_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()


def test_script_entrypoint_resolves_signal_data_environment(tmp_path: Path) -> None:
    path = tmp_path / "merged_signals.csv"
    pd.DataFrame(
        {
            "trade_date": ["2025-05-16"],
            "stock_code": ["300001.SZ"],
            "score": [0.9],
        }
    ).to_csv(path, index=False)
    env = os.environ.copy()
    env["SIGNAL_DATA_DIR"] = str(tmp_path)

    completed = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "check_topn_slice.py"),
            "--date",
            "2025-05-16",
            "--top",
            "1",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert "TopN complete for 2025-05-16: rows=1 top=1" in completed.stdout


def test_main_writes_incomplete_report_and_returns_nonzero(tmp_path, monkeypatch):
    path = tmp_path / "merged_signals.csv"
    json_out = tmp_path / "topn_slice.json"
    pd.DataFrame(
        {
            "trade_date": ["2025-05-16"] * 2,
            "stock_code": ["300001.SZ", "300002.SZ"],
            "score": [0.9, 0.8],
        }
    ).to_csv(path, index=False)
    monkeypatch.setattr(
        "sys.argv",
        [
            "check_topn_slice.py",
            "--date",
            "2025-05-16",
            "--top",
            "10",
            "--path",
            str(path),
            "--json-out",
            str(json_out),
        ],
    )

    assert main() == 1
    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert payload["status"] == "topn_slice_incomplete"
    assert payload["rows"] == 2
    assert payload["top"] == 10


def test_build_slice_report_rejects_non_positive_top(tmp_path):
    path = tmp_path / "merged_signals.csv"
    path.write_text("trade_date,stock_code\n2025-05-16,300001.SZ\n", encoding="utf-8")

    with pytest.raises(ValueError, match="positive integer"):
        build_slice_report(path, "2025-05-16", top=0)
