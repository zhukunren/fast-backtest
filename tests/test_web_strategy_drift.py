from __future__ import annotations

import pytest

from tools.audit_web_strategy_drift import build_drift_report


pytestmark = pytest.mark.integration


def test_web_strategy_drift_report_has_complete_canonical_coverage() -> None:
    report = build_drift_report()

    assert report["status"] == "ok"
    assert report["counts"] == {
        "web_owners": 27,
        "canonical_missing": 0,
        "in_sync": 8,
        "source_drift": 14,
        "logic_drift": 5,
        "drift": 19,
    }
    assert [row["name"] for row in report["rows"]] == sorted(
        (row["name"] for row in report["rows"]),
        key=str.casefold,
    )
    assert all(row["canonical"] for row in report["rows"])
    assert report["similarity"]["min"] is not None
    assert report["similarity"]["max"] == pytest.approx(1.0)
