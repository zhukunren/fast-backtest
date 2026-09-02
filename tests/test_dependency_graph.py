from __future__ import annotations

from pathlib import Path

import pytest

from tools.audit_dependency_graph import audit_dependency_graph, build_dependency_graph, find_cycles


ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.unit


def test_active_product_dependency_graph_is_acyclic() -> None:
    report = audit_dependency_graph(ROOT)

    assert report["ok"] is True
    assert report["cycle_count"] == 0
    assert report["module_count"] > 500
    assert report["edge_count"] > report["module_count"]


def test_find_cycles_returns_strongly_connected_components() -> None:
    graph = {
        "a": ("b",),
        "b": ("c",),
        "c": ("a",),
        "isolated": (),
    }

    assert find_cycles(graph) == [("a", "b", "c")]


def test_build_dependency_graph_resolves_relative_imports(tmp_path: Path) -> None:
    package = tmp_path / "app"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    first = package / "first.py"
    second = package / "second.py"
    first.write_text("from .second import value\n", encoding="utf-8")
    second.write_text("value = 1\n", encoding="utf-8")

    graph = build_dependency_graph((package / "__init__.py", first, second), root=tmp_path)

    assert graph["app.first"] == ("app.second",)
    assert find_cycles(graph) == []
