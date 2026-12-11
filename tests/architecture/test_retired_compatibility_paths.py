from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest

from tools import full_quality_gate
from tools._support.module_inventory import workspace_python_paths
from web.runs import config as run_config
from web.server import app

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.unit


def _tree(relative: str) -> ast.Module:
    path = ROOT / relative
    return ast.parse(path.read_text(encoding="utf-8"), filename=relative)


def test_retired_terminal_close_protocol_stays_out_of_runtime_sources() -> None:
    roots = {"app", "backtest", "config", "core", "data", "strategies", "trading", "web"}
    retired = {"tradable_only", "forced_window_close", "force_sell_at_end", "exit_is_forced"}
    violations = []
    for relative in workspace_python_paths(ROOT):
        if relative.split("/", 1)[0] not in roots or relative.startswith(("web/tests/", "web/strategy_library/")):
            continue
        nodes = list(ast.walk(_tree(relative)))
        names = {
            value
            for node in nodes
            for field in ("id", "attr", "arg", "name")
            if isinstance(value := getattr(node, field, None), str)
        }
        names.update(node.value for node in nodes if isinstance(node, ast.Constant) and isinstance(node.value, str))
        if found := sorted(token for token in retired if any(token in name for name in names)):
            violations.append((relative, found))
    assert violations == []
    merge = _tree("src/backtest/netvalue/merge.py")
    assert not any(
        isinstance(node, ast.Call)
        and (getattr(node.func, "id", None) == "setattr" or getattr(node.func, "attr", None) == "setattr")
        for node in ast.walk(merge)
    )


def _module_functions(relative: str) -> set[str]:
    return {node.name for node in _tree(relative).body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def _class_methods(relative: str, class_name: str) -> set[str]:
    class_node = next(
        node for node in _tree(relative).body if isinstance(node, ast.ClassDef) and node.name == class_name
    )
    return {node.name for node in class_node.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def test_legacy_web_namespaces_and_global_status_routes_stay_retired() -> None:
    routes = {rule.rule for rule in app.url_map.iter_rules()}
    retired = {
        "/api/library",
        "/api/library/health",
        "/api/compare/enhanced",
        "/api/backtest/run",
        "/api/backtest/status",
    }

    assert routes.isdisjoint(retired)
    assert "/api/strategies" in routes
    assert "/api/strategy-runs" in routes
    assert "/api/strategy-runs/<task_id>" in routes


def test_runtime_compatibility_aliases_stay_removed() -> None:
    assert "_compute_env_fingerprint" not in _module_functions("config/config_cache.py")
    assert "_portfolio_signal_allocation_section" not in _module_functions("config/sections_trading.py")
    assert "pick_env_aliases" not in _module_functions("config/loader_utils.py")
    sections_runtime = (ROOT / "config" / "sections_runtime.py").read_text(encoding="utf-8")
    assert 'run_mode in {"signal", "single_stock"}' not in sections_runtime
    assert "_FORCE_CLOSE_ALIASES" not in (ROOT / "src" / "core" / "contracts" / "config_validation.py").read_text(
        encoding="utf-8"
    )
    assert "_LIBRARY_KEY_ALIASES" not in (ROOT / "web" / "runs" / "config.py").read_text(encoding="utf-8")
    assert "run.build_trade_segments" not in (ROOT / "web" / "library" / "cache_identity.py").read_text(
        encoding="utf-8"
    )
    assert "__getattr__" not in _module_functions("data/market_data.py")
    assert "_resolve_tushare_runtime" not in _module_functions("data/trade_calendar.py")
    assert {"factor_config_hash", "config_hash"}.isdisjoint(
        _class_methods("src/quant_runtime/contracts.py", "RunContract")
    )
    assert "start" not in _class_methods("web/tasks/progress.py", "SharedProgressState")
    assert "check" not in _class_methods("src/backtest/constraints.py", "HardRuleConstraint")


def test_panel_cli_has_no_private_helper_mirroring() -> None:
    source = (ROOT / "tools" / "build_panel_parquet.py").read_text(encoding="utf-8")

    assert "_configure_runtime" not in source
    assert "_legacy_" not in source
    assert "panel_build_sources" not in source
    assert "from tools.update_panel_online import main" in source


def test_database_only_tools_are_retired() -> None:
    for relative in (
        "tools/update_data.py",
        "tools/build_summary_table.py",
        "tools/_support/update_data_storage.py",
        "tools/_support/panel_build_runtime.py",
        "data/mysql_support.py",
        "data/market_data_mysql.py",
    ):
        assert not (ROOT / relative).exists()


def test_quality_gate_sets_cannot_restore_skip_flags() -> None:
    build_parameters = inspect.signature(full_quality_gate.build_gate_commands).parameters
    run_parameters = inspect.signature(full_quality_gate.run_full_quality_gate).parameters

    assert "gate_set" in build_parameters
    assert "gate_set" in run_parameters
    assert {"skip_perf", "skip_hotpath"}.isdisjoint(build_parameters)
    assert {"skip_perf", "skip_hotpath"}.isdisjoint(run_parameters)


def test_web_production_sources_do_not_restore_retired_route_tokens() -> None:
    retired_tokens = ("/api/library", "/api/compare/enhanced", "/api/backtest/run", "/api/backtest/status")
    failures: list[str] = []
    for path in sorted((ROOT / "web").glob("*.py"), key=lambda item: str(item).casefold()):
        source = path.read_text(encoding="utf-8")
        found = [token for token in retired_tokens if token in source]
        if found:
            failures.append(f"{path.relative_to(ROOT).as_posix()}: {found}")
    assert failures == []


def test_web_run_overrides_ignore_retired_trade_segment_key(tmp_path: Path) -> None:
    overrides = run_config.build_library_run_overrides({"run.build_trade_segments": "1"}, output_root=tmp_path)

    assert "run.build_trade_segments" not in overrides
    assert "run.build_topn_trade_segments_report" not in overrides
