from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools import audit_dependency_graph as dependency_audit
from tools.audit_dependency_graph import (
    audit_dependency_graph,
    build_dependency_graph,
    collect_source_files,
    find_cycles,
)

ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.unit


def test_active_product_module_and_package_graphs_are_acyclic() -> None:
    report = audit_dependency_graph(ROOT)

    assert report["ok"] is True
    assert report["cycle_count"] == 0
    assert report["package_cycle_count"] == 0
    assert report["module_count"] > 500
    assert report["edge_count"] > report["module_count"]


def test_audit_rejects_package_cycle_without_module_cycle(tmp_path: Path, monkeypatch, capsys) -> None:
    sources = {
        "app/entry.py": "from core.layout import layout\n",
        "app/settings.py": "ready = True\n",
        "core/layout.py": "layout = 1\n",
        "core/schema.py": "from app.settings import ready\n",
    }
    for relative, source in sources.items():
        path = tmp_path / relative
        path.parent.mkdir(exist_ok=True)
        path.write_text(source, encoding="utf-8")
    monkeypatch.setattr(dependency_audit, "ROOT", tmp_path)

    report = tmp_path / "audit.json"
    assert dependency_audit.main(["--json-out", str(report)]) == 1
    payload = json.loads(report.read_bytes())
    assert payload["ok"] is False
    assert payload["cycle_count"] == 0
    assert payload["package_cycle_count"] == 1
    assert payload["package_cycles"] == [["app", "core"]]
    assert "package dependency cycle among app, core" in capsys.readouterr().out


def test_find_cycles_returns_strongly_connected_components() -> None:
    graph = {"a": ("b",), "b": ("c",), "c": ("a",), "isolated": ()}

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


def test_package_initializer_relative_import_keeps_the_package(tmp_path: Path) -> None:
    package = tmp_path / "core" / "contracts"
    package.mkdir(parents=True)
    init = package / "__init__.py"
    values = package / "values.py"
    init.write_text("from .values import Value\n", encoding="utf-8")
    values.write_text("Value = int\n", encoding="utf-8")
    graph = build_dependency_graph((init, values), root=tmp_path)
    assert graph["core.contracts"] == ("core.contracts.values",)


def _business_owner(module: str) -> str:
    if module == "app" or module.startswith("strategy_library"):
        return "daily_cli"
    # quant_runtime is the v1.quant_runtime shared owner in module_inventory;
    # the same shared-to-business prohibition must also cover its own imports.
    if module.startswith(("factor_runtime", "factor_library", "web.factor_library", "projects.factor_research")):
        return "factor"
    if module.startswith("web"):
        return "web"
    return "shared"


def test_shared_runtime_does_not_import_business_implementations() -> None:
    graph = build_dependency_graph(collect_source_files(ROOT), root=ROOT)
    violations = []
    for module, dependencies in graph.items():
        if module.startswith("tools.") or _business_owner(module) != "shared":
            continue
        for dependency in dependencies:
            if _business_owner(dependency) != "shared":
                violations.append((module, dependency))
    assert violations == []
    from strategies.api import _EXPORTS

    assert all(_business_owner(module) == "shared" for module, _ in _EXPORTS.values())


def test_web_uses_shared_session_services_without_importing_cli_entry() -> None:
    graph = build_dependency_graph(collect_source_files(ROOT), root=ROOT)
    imported_app = {
        dep
        for module, deps in graph.items()
        if module.startswith("web.") and ".tests." not in module
        for dep in deps
        if dep == "app" or dep.startswith("app.")
    }
    assert imported_app == {
        "app.agent_backtest_service",
        "app.authoring_inputs",
        "app.authoring_worker",
        "app.backtest_session_service",
        "app.session_metadata",
        "app.runtime_host",
        "app.runtime_request",
        "app.strategy_execution",
    }
    assert "app.runtime_request" in graph["web.execution"]
    assert {"app.agent_backtest_service", "app.authoring_worker"}.issubset(
        graph["web.domains.codex.execution.backtest_worker"]
    )
    assert "app.strategy_execution" in graph["web.domains.codex.requests.request_contract"]
    assert "app.strategy_execution" in graph["web.strategies.execution_trust"]
    assert "backtest.engines.registry" not in graph["web.domains.codex.requests.request_contract"]
    assert "strategies.isolation.adapter" not in graph["web.strategies.execution_trust"]
    runtime_host_consumers = {
        module
        for module, deps in graph.items()
        if module.startswith("web.") and ".tests." not in module and "app.runtime_host" in deps
    }
    assert runtime_host_consumers == {"web.library.worker"}
    authoring_input_consumers = {
        module
        for module, deps in graph.items()
        if module.startswith("web.") and ".tests." not in module and "app.authoring_inputs" in deps
    }
    assert authoring_input_consumers == {
        "web.domains.codex.requests.contract",
        "web.domains.codex.requests.result_projection",
    }


def test_web_library_read_domain_keeps_publication_and_task_ownership_separate() -> None:
    graph = build_dependency_graph(collect_source_files(ROOT), root=ROOT)
    catalog = "web.domains.library.catalog"
    reports = "web.domains.library.reports"
    assert {catalog, reports}.issubset(graph["web.server"])
    assert {"web.domains.library.catalog_entry", "web.domains.library.catalog_views"}.issubset(graph[catalog])
    assert "web.domains.library.results" in graph["web.server"]
    assert "web.domains.library.summary_views" in graph["web.server"]
    assert {catalog, "web.domains.library.report_views"}.issubset(graph[reports])
    forbidden = {
        "web.tasks.backtest_queue",
        "web.library.cache_publication",
        "web.library_catalog",
        "web.library.curves",
        "web.library.queue_runtime",
        "web.library.runtime",
        "web.shared.research_tasks",
    }
    violations = [
        (module, dependency)
        for module, dependencies in graph.items()
        if module == "web.domains.library" or module.startswith("web.domains.library.")
        for dependency in dependencies
        if dependency in forbidden or (dependency == catalog and module != reports)
    ]
    assert violations == []


def test_factor_runtime_does_not_import_cli_or_web_implementations() -> None:
    graph = build_dependency_graph(collect_source_files(ROOT), root=ROOT)
    assert "factor_runtime.contracts" in graph["factor_runtime.evaluator"]
    assert "factor_runtime.cli" in graph["projects.factor_research.__main__"]
    assert not any(dep == "factor_library" or dep.startswith("factor_library.") for dep in graph["factor_runtime.cli"])
    violations = [
        (module, dep)
        for module, deps in graph.items()
        if _business_owner(module) == "factor"
        for dep in deps
        if _business_owner(dep) in {"web", "daily_cli"}
    ]
    assert violations == []


def test_business_subsystems_do_not_import_peer_implementations() -> None:
    graph = build_dependency_graph(collect_source_files(ROOT), root=ROOT)
    violations = [
        (module, dep)
        for module, deps in graph.items()
        if _business_owner(module) != "shared" and ".tests." not in module
        for dep in deps
        if _business_owner(dep) not in {"shared", _business_owner(module)}
    ]
    assert violations == []
