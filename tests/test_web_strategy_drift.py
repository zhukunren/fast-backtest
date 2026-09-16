from __future__ import annotations

import json

import pytest

from tools.audit_web_strategy_drift import (
    DEFAULT_BASELINE,
    DEFAULT_DISPOSITIONS,
    _is_signal_web_owner,
    _validate_dispositions,
    build_drift_report,
    compare_drift_baseline,
)


pytestmark = pytest.mark.integration


def test_web_strategy_drift_report_has_complete_canonical_coverage() -> None:
    report = build_drift_report()

    assert report["status"] == "ok"
    assert report["counts"] == {
        "web_owners": 27,
        "canonical_missing": 0,
        "in_sync": 0,
        "source_drift": 21,
        "logic_drift": 6,
        "drift": 27,
    }
    assert [row["name"] for row in report["rows"]] == sorted(
        (row["name"] for row in report["rows"]),
        key=str.casefold,
    )
    assert all(row["canonical"] for row in report["rows"])
    assert report["similarity"]["min"] is not None
    assert report["similarity"]["max"] == pytest.approx(1.0)


def test_web_strategy_drift_report_matches_frozen_baseline() -> None:
    report = build_drift_report()
    baseline = json.loads(DEFAULT_BASELINE.read_text(encoding="utf-8"))

    assert compare_drift_baseline(report, baseline) == []
    dispositions = json.loads(DEFAULT_DISPOSITIONS.read_text(encoding="utf-8"))
    assert _validate_dispositions(report, DEFAULT_DISPOSITIONS) == []
    assert {row["name"] for row in dispositions["rows"]} == {
        row["name"] for row in report["rows"] if row["status"] == "logic_drift"
    }


def test_web_strategy_drift_baseline_comparison_detects_changed_rows() -> None:
    report = build_drift_report()
    baseline = {**report, "rows": list(report["rows"])}
    baseline["rows"][0] = {**baseline["rows"][0], "status": "in_sync"}

    assert compare_drift_baseline(report, baseline) == ["rows"]


def test_web_strategy_drift_dispositions_reject_stale_owner(tmp_path) -> None:
    report = build_drift_report()
    payload = json.loads(DEFAULT_DISPOSITIONS.read_text(encoding="utf-8"))
    payload["rows"].append({**payload["rows"][0], "name": "stale_owner"})
    path = tmp_path / "dispositions.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    failures = _validate_dispositions(report, path)

    assert any("non-logic-drift owners" in failure for failure in failures)


def test_target_weight_web_owner_is_excluded_from_signal_drift_scope() -> None:
    assert _is_signal_web_owner(
        DEFAULT_BASELINE.parents[1],
        "web/strategy_library/target_weight_reference/strategy.py",
    ) is False
