from __future__ import annotations

import packaging.markers
import pytest

from tools.audit_ci_constraints import _requirement_roots, audit_ci_constraints, parse_exact_pins


def test_parse_exact_pins_rejects_ranges_and_duplicates(tmp_path) -> None:
    path = tmp_path / "constraints.txt"
    path.write_text("demo==1.0\ndemo==1.0\nother>=2\n", encoding="utf-8")

    pins, violations = parse_exact_pins(path)

    assert pins == {"demo": "1.0"}
    assert {item["kind"] for item in violations} == {"duplicate_constraint", "constraint_not_exact"}


def test_current_ci_dependency_closure_is_exactly_pinned() -> None:
    payload = audit_ci_constraints()

    assert payload["ok"], payload["violations"]
    assert payload["closure_count"] > 20


def test_direct_dependency_roots_respect_environment_markers(tmp_path) -> None:
    requirements = tmp_path / "requirements.txt"
    requirements.write_text(
        'active-runtime>=1; python_version >= "3.11"\ninactive-runtime>=1; python_version < "1.0"\nalways-runtime>=1\n',
        encoding="utf-8",
    )
    roots = _requirement_roots(requirements)
    assert "active-runtime" in roots
    assert "always-runtime" in roots
    assert "inactive-runtime" not in roots


@pytest.mark.parametrize("platform", ["Windows", "Linux"])
def test_windows_native_dependency_is_a_root_only_on_windows(tmp_path, monkeypatch, platform) -> None:
    requirements = tmp_path / "requirements.txt"
    requirements.write_text('mini-racer>=0.14.1; platform_system == "Windows"\n', encoding="utf-8")
    environment = {**packaging.markers.default_environment(), "platform_system": platform}
    monkeypatch.setattr(packaging.markers, "default_environment", lambda: environment)
    assert ("mini-racer" in _requirement_roots(requirements)) is (platform == "Windows")
