from __future__ import annotations

from tools.audit_complexity import ComplexityRecord, evaluate_complexity
from tools.audit_maintainability import FileSizeRecord, evaluate_file_sizes


def test_large_file_ratchet_rejects_count_and_line_growth() -> None:
    payload = evaluate_file_sizes(
        [
            FileSizeRecord(path="a.py", lines=700),
            FileSizeRecord(path="b.py", lines=600),
        ],
        line_limit=1200,
        budgets={},
        large_file_threshold=500,
        large_file_count_budget=1,
        large_file_lines_budget=1200,
    )

    assert {item["kind"] for item in payload["violations"]} == {
        "large_file_count_budget_exceeded",
        "large_file_lines_budget_exceeded",
    }


def test_large_file_ratchet_rejects_stale_aggregate_budgets() -> None:
    payload = evaluate_file_sizes(
        [FileSizeRecord(path="a.py", lines=600)],
        line_limit=1200,
        budgets={},
        large_file_threshold=500,
        large_file_count_budget=2,
        large_file_lines_budget=700,
    )

    assert {item["kind"] for item in payload["violations"]} == {
        "stale_large_file_count_budget",
        "stale_large_file_lines_budget",
    }


def test_advisory_complexity_ratchet_rejects_growth() -> None:
    payload = evaluate_complexity(
        [
            ComplexityRecord(path="a.py", symbol="a", complexity=20, line=1),
            ComplexityRecord(path="b.py", symbol="b", complexity=16, line=1),
        ],
        threshold=30,
        budgets={},
        advisory_threshold=15,
        advisory_count_budget=1,
        advisory_excess_budget=5,
        advisory_max_budget=19,
    )

    assert {item["kind"] for item in payload["violations"]} == {
        "advisory_complexity_count_budget_exceeded",
        "advisory_complexity_excess_budget_exceeded",
        "advisory_complexity_max_budget_exceeded",
    }


def test_advisory_complexity_ratchet_rejects_stale_budgets() -> None:
    payload = evaluate_complexity(
        [ComplexityRecord(path="a.py", symbol="a", complexity=16, line=1)],
        threshold=30,
        budgets={},
        advisory_threshold=15,
        advisory_count_budget=2,
        advisory_excess_budget=2,
        advisory_max_budget=17,
    )

    assert {item["kind"] for item in payload["violations"]} == {
        "stale_advisory_complexity_count_budget",
        "stale_advisory_complexity_excess_budget",
        "stale_advisory_complexity_max_budget",
    }
