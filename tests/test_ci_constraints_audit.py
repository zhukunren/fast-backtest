from __future__ import annotations

from tools.audit_ci_constraints import audit_ci_constraints, parse_exact_pins


def test_parse_exact_pins_rejects_ranges_and_duplicates(tmp_path) -> None:
    path = tmp_path / "constraints.txt"
    path.write_text("demo==1.0\ndemo==1.0\nother>=2\n", encoding="utf-8")

    pins, violations = parse_exact_pins(path)

    assert pins == {"demo": "1.0"}
    assert {item["kind"] for item in violations} == {
        "duplicate_constraint",
        "constraint_not_exact",
    }


def test_current_ci_dependency_closure_is_exactly_pinned() -> None:
    payload = audit_ci_constraints()

    assert payload["ok"], payload["violations"]
    assert payload["closure_count"] > 20
