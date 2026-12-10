from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools import generate_dependency_diagram as generator
from tools.audit_dependency_graph import build_dependency_graph, collect_source_files

pytestmark = pytest.mark.unit


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_package_graph_collapses_module_edges() -> None:
    module_graph = {
        "app.entry": ("core.contracts.models", "backtest.runner"),
        "backtest.runner": ("core.contracts.models",),
        "core.contracts.models": (),
    }

    assert generator.package_dependency_graph(module_graph) == {
        "app": ("backtest", "core"),
        "backtest": ("core",),
        "core": (),
    }


def test_generated_payload_and_mermaid_are_deterministic(tmp_path: Path) -> None:
    source_root = tmp_path / "app"
    _write(source_root / "entry.py", "from core.contracts import models\n")
    _write(tmp_path / "core" / "contracts" / "models.py", "VALUE = 1\n")
    paths = collect_source_files(tmp_path)
    module_graph = build_dependency_graph(paths, root=tmp_path)
    selected = generator.select_graph(module_graph, granularity="package")

    payload = generator.build_graph_payload(module_graph, selected, source_file_count=len(paths), granularity="package")
    mmd = generator.render_mermaid(selected, granularity="package")

    assert payload["nodes"] == ["app", "core"]
    assert payload["edges"] == [{"source": "app", "target": "core"}]
    assert "%% AUTO-GENERATED FILE. DO NOT EDIT." in mmd
    assert "n_app --> n_core" in mmd
    assert mmd == generator.render_mermaid(selected, granularity="package")


def test_main_writes_and_checks_json_mermaid_and_dot(tmp_path: Path) -> None:
    _write(
        tmp_path / "app" / "entry.py",
        "import typing as annotations\n"
        "from typing import TYPE_CHECKING as checking_types\n"
        "if checking_types:\n"
        "    from backtest import results\n"
        "    from core.contracts import models\n"
        "else:\n"
        "    from data import market_panel\n"
        "if annotations.TYPE_CHECKING:\n"
        "    from trading import market_rules\n",
    )
    _write(tmp_path / "app" / "other.py", "from core.contracts import models\n")
    _write(tmp_path / "backtest" / "results.py", "")
    _write(tmp_path / "core" / "contracts" / "models.py", "VALUE = 1\n")
    _write(tmp_path / "data" / "market_panel.py", "")
    _write(tmp_path / "trading" / "market_rules.py", "")
    json_out = tmp_path / "artifacts" / "graph.json"
    mmd_out = tmp_path / "artifacts" / "graph.mmd"
    dot_out = tmp_path / "artifacts" / "graph.dot"

    args = ["--root", str(tmp_path), "--json-out", str(json_out), "--mmd-out", str(mmd_out), "--dot-out", str(dot_out)]
    assert generator.main(args) == 0
    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert payload["edge_count"] == 4
    assert payload["type_checking_only_edges"] == [
        {"source": "app", "target": "backtest"},
        {"source": "app", "target": "trading"},
    ]
    mermaid = mmd_out.read_text(encoding="utf-8")
    assert "n_app -. TYPE_CHECKING .-> n_backtest" in mermaid
    assert "n_app --> n_core" in mermaid
    assert "n_app --> n_data" in mermaid
    assert '"app" -> "trading" [style=dashed, label="TYPE_CHECKING"];' in dot_out.read_text(encoding="utf-8")
    assert generator.main([*args, "--check"]) == 0

    mmd_out.write_text(mmd_out.read_text(encoding="utf-8") + "stale\n", encoding="utf-8")
    assert generator.main([*args, "--check"]) == 1
