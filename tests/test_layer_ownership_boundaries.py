from __future__ import annotations

import ast
import inspect
from importlib import import_module
from pathlib import Path

from tests.test_import_boundaries import _assert_no_forbidden_import_prefixes, _imported_modules

ROOT = Path(__file__).resolve().parents[1]


def test_domain_layers_do_not_depend_on_application_entrypoints() -> None:
    _assert_no_forbidden_import_prefixes(
        base_dirs=("backtest", "data", "strategies", "strategy_library", "trading"), forbidden_prefixes=("app", "web")
    )


def test_application_layer_does_not_depend_on_tool_entrypoints() -> None:
    _assert_no_forbidden_import_prefixes(base_dirs=("app",), forbidden_prefixes=("tools",))


def test_strategy_layer_does_not_depend_on_backtest() -> None:
    _assert_no_forbidden_import_prefixes(base_dirs=("strategies",), forbidden_prefixes=("backtest",))


def test_web_authoring_worker_does_not_depend_on_tool_entrypoints() -> None:
    imports = _imported_modules(ROOT / "web" / "domains" / "codex" / "execution" / "backtest_worker.py")

    assert sorted((name for name in imports if name.split(".")[0] == "tools"), key=str.casefold) == []


def test_library_projection_imports_share_the_domain_implementation() -> None:
    for legacy_module, domain_module in (
        ("catalog", "catalog"),
        ("catalog_entry", "catalog_entry"),
        ("catalog_views", "catalog_views"),
        ("curves", "results"),
        ("reports", "reports"),
        ("summary_views", "summary_views"),
    ):
        compatibility = import_module(f"web.library_{legacy_module}")
        owner = import_module(f"web.domains.library.{domain_module}")

        assert compatibility.__all__
        for name in compatibility.__all__:
            assert getattr(compatibility, name) is getattr(owner, name)


def test_backtest_csv_writes_are_owned_by_reporting_layer() -> None:
    violations: list[str] = []
    for path in sorted((ROOT / "backtest").rglob("*.py"), key=lambda item: str(item).casefold()):
        relative = path.relative_to(ROOT).as_posix()
        if relative.startswith("backtest/reporting/"):
            continue
        if ".to_csv(" in path.read_text(encoding="utf-8"):
            violations.append(relative)

    assert violations == []


def test_low_level_netvalue_and_evaluation_do_not_dispatch_on_engine_names() -> None:
    forbidden_tokens = ("portfolio.engine", "engine_id", "is_slot_like_portfolio_engine", "normalize_portfolio_engine")
    violations: list[str] = []
    for relative_dir in ("backtest/netvalue", "backtest/evaluation"):
        base = ROOT / relative_dir
        for path in sorted(base.rglob("*.py"), key=lambda item: str(item).casefold()):
            text = path.read_text(encoding="utf-8")
            found = [token for token in forbidden_tokens if token in text]
            if found:
                violations.append(f"{path.relative_to(ROOT)} -> {found}")

    assert violations == []


def test_web_holdings_projection_modules_keep_one_way_dependencies() -> None:
    common_imports = _imported_modules(ROOT / "web" / "holdings" / "common.py")
    broker_imports = _imported_modules(ROOT / "web" / "holdings" / "broker.py")
    slot_like_imports = _imported_modules(ROOT / "web" / "holdings" / "slot_like.py")

    assert common_imports.isdisjoint({"web.holdings.broker", "web.holdings.slot_like"})
    assert "web.holdings.slot_like" not in broker_imports
    assert "web.holdings.broker" not in slot_like_imports


def test_web_holdings_package_has_no_compatibility_reexports() -> None:
    package_path = ROOT / "web" / "holdings" / "__init__.py"
    tree = ast.parse(package_path.read_text(encoding="utf-8"))

    imports = [node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))]
    assigned_names = {
        target.id
        for node in ast.walk(tree)
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        for target in (node.targets if isinstance(node, ast.Assign) else (node.target,))
        if isinstance(target, ast.Name)
    }

    assert imports == []
    assert "__all__" not in assigned_names


def test_web_holdings_implementation_files_stay_below_500_lines() -> None:
    relative_paths = (
        Path("web/export_holdings.py"),
        Path("web/holdings/broker.py"),
        Path("web/holdings/common.py"),
        Path("web/holdings/slot_like.py"),
    )

    line_counts = {
        path.as_posix(): len((ROOT / path).read_text(encoding="utf-8").splitlines()) for path in relative_paths
    }

    assert {path: lines for path, lines in line_counts.items() if lines >= 500} == {}


def test_web_insights_modules_keep_one_way_dependencies() -> None:
    module_paths = {
        "metrics": ROOT / "web" / "insights" / "metrics.py",
        "strategy_analysis": ROOT / "web" / "insights" / "strategy_analysis.py",
        "holding_review": ROOT / "web" / "insights" / "holding_review.py",
        "health": ROOT / "web" / "insights" / "health.py",
    }
    peer_modules = {f"web.insights.{name}" for name in module_paths}
    imports = {name: _imported_modules(path) & peer_modules for name, path in module_paths.items()}

    assert imports == {
        "metrics": set(),
        "strategy_analysis": {"web.insights.metrics"},
        "holding_review": set(),
        "health": set(),
    }


def test_web_insights_package_has_no_compatibility_reexports() -> None:
    package_path = ROOT / "web" / "insights" / "__init__.py"
    tree = ast.parse(package_path.read_text(encoding="utf-8"))

    imports = [node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))]
    assigned_names = {
        target.id
        for node in ast.walk(tree)
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        for target in (node.targets if isinstance(node, ast.Assign) else (node.target,))
        if isinstance(target, ast.Name)
    }

    assert imports == []
    assert "__all__" not in assigned_names


def test_web_insights_implementation_files_stay_below_500_lines() -> None:
    relative_paths = (
        Path("web/insights/metrics.py"),
        Path("web/insights/strategy_analysis.py"),
        Path("web/insights/holding_review.py"),
        Path("web/insights/health.py"),
    )

    assert not (ROOT / "web" / "library_insights.py").exists()
    line_counts = {
        path.as_posix(): len((ROOT / path).read_text(encoding="utf-8").splitlines()) for path in relative_paths
    }
    assert {path: lines for path, lines in line_counts.items() if lines >= 500} == {}


def test_web_insight_owners_expose_explicit_entrypoints() -> None:
    from web.insights.health import get_library_health
    from web.insights.holding_review import compute_library_holding_trade_review
    from web.insights.metrics import compute_derived_metrics
    from web.insights.strategy_analysis import (
        compute_enhanced_compare,
        compute_library_market_state_analysis,
        compute_library_strategy_analysis,
    )

    expected = {
        compute_derived_metrics: ("name", "snapshot"),
        compute_library_strategy_analysis: ("name", "snapshot"),
        compute_library_market_state_analysis: ("name", "snapshot"),
        compute_library_holding_trade_review: ("name", "snapshot"),
        compute_enhanced_compare: ("names",),
        get_library_health: (),
    }
    for function, parameter_names in expected.items():
        signature = inspect.signature(function)
        assert tuple(signature.parameters) == parameter_names

    for function in (
        compute_derived_metrics,
        compute_library_strategy_analysis,
        compute_library_market_state_analysis,
        compute_library_holding_trade_review,
    ):
        snapshot = inspect.signature(function).parameters["snapshot"]
        assert snapshot.kind is inspect.Parameter.KEYWORD_ONLY
        assert snapshot.default is None


def test_run_protocol_modules_keep_one_way_dependencies() -> None:
    module_paths = {
        "compiled_plan": ROOT / "app" / "run_protocol" / "compiled_plan.py",
        "research_audit": ROOT / "app" / "run_protocol" / "research_audit.py",
        "experiment_record": ROOT / "app" / "run_protocol" / "experiment_record.py",
    }
    peer_modules = set(module_paths)
    imports = {name: _imported_modules(path) & peer_modules for name, path in module_paths.items()}

    assert imports == {
        "compiled_plan": set(),
        "research_audit": {"experiment_record"},
        "experiment_record": {"compiled_plan"},
    }
    orchestrator_imports = _imported_modules(ROOT / "app" / "run_protocol_artifacts.py")
    assert "run_protocol.artifact_manifest" not in orchestrator_imports
    assert orchestrator_imports & {f"run_protocol.{name}" for name in module_paths} == {
        f"run_protocol.{name}" for name in module_paths
    }


def test_run_protocol_package_has_no_compatibility_reexports() -> None:
    package_path = ROOT / "app" / "run_protocol" / "__init__.py"
    tree = ast.parse(package_path.read_text(encoding="utf-8"))

    imports = [node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))]
    assigned_names = {
        target.id
        for node in ast.walk(tree)
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        for target in (node.targets if isinstance(node, ast.Assign) else (node.target,))
        if isinstance(target, ast.Name)
    }

    assert imports == []
    assert "__all__" not in assigned_names


def test_run_protocol_implementation_files_stay_below_500_lines() -> None:
    relative_paths = (
        Path("app/run_protocol_artifacts.py"),
        Path("app/run_protocol/compiled_plan.py"),
        Path("app/run_protocol/research_audit.py"),
        Path("app/run_protocol/experiment_record.py"),
    )
    line_counts = {
        path.as_posix(): len((ROOT / path).read_text(encoding="utf-8").splitlines()) for path in relative_paths
    }

    assert {path: lines for path, lines in line_counts.items() if lines >= 500} == {}


def test_run_protocol_public_entrypoints_stay_stable() -> None:
    from app import run_protocol_artifacts

    expected_parameters = {
        "build_compiled_plan": ("ctx", "meta"),
        "build_research_audit": ("ctx", "meta", "result"),
        "build_robustness_report": ("ctx", "result"),
        "write_artifact_manifest": ("ctx", "paths", "require_complete"),
        "write_completed_run_protocol_artifacts": ("ctx", "meta", "result"),
    }
    for name, parameter_names in expected_parameters.items():
        signature = inspect.signature(getattr(run_protocol_artifacts, name))
        assert tuple(signature.parameters) == parameter_names

    complete = inspect.signature(run_protocol_artifacts.write_artifact_manifest).parameters["require_complete"]
    assert complete.kind is inspect.Parameter.KEYWORD_ONLY
    assert complete.default is False

    assert run_protocol_artifacts.__all__ == [
        "RUN_PROTOCOL_SCHEMA_VERSION",
        "build_compiled_plan",
        "build_research_audit",
        "build_robustness_report",
        "write_artifact_manifest",
        "write_completed_run_protocol_artifacts",
    ]


def test_market_data_modules_keep_one_way_dependencies() -> None:
    frame_imports = _imported_modules(ROOT / "data" / "market_data_frames.py")
    foundation_imports = set()
    for filename in ("local_source.py", "market_data_l2.py"):
        foundation_imports.update(_imported_modules(ROOT / "data" / filename))

    assert "market_data_mysql" not in frame_imports
    assert "market_data_mysql" not in foundation_imports


def test_market_data_implementation_files_stay_below_500_lines() -> None:
    relative_paths = (
        Path("data/local_source.py"),
        Path("data/market_data.py"),
        Path("data/market_data_frames.py"),
        Path("data/market_data_l2.py"),
    )
    line_counts = {
        path.as_posix(): len((ROOT / path).read_text(encoding="utf-8").splitlines()) for path in relative_paths
    }

    assert not (ROOT / "data" / "preload_support.py").exists()
    assert {path: lines for path, lines in line_counts.items() if lines >= 500} == {}


def test_market_data_public_reader_signatures_stay_stable() -> None:
    from data import market_data

    expected_parameters = {
        "read_daily": ("symbol_code", "symbol_type", "start_date", "end_date", "columns", "cfg", "config_loader"),
        "read_thsindex_daily": ("ths_index_code", "start_date", "end_date", "columns", "cfg", "config_loader"),
        "read_ohlcv": ("symbol_code", "symbol_type", "start_date", "end_date", "cfg", "config_loader"),
        "probe_ohlcv_availability": ("symbol_codes", "symbol_type", "start_date", "end_date", "cfg", "config_loader"),
        "preload_ohlcv_frames": (
            "symbol_codes",
            "symbol_type",
            "start_date",
            "end_date",
            "cfg",
            "config_loader",
            "allow_missing",
            "progress_desc",
            "show_progress",
        ),
    }
    for name, parameter_names in expected_parameters.items():
        signature = inspect.signature(getattr(market_data, name))
        assert tuple(signature.parameters) == parameter_names
        cfg = signature.parameters["cfg"]
        assert cfg.kind is inspect.Parameter.KEYWORD_ONLY
        assert cfg.default is inspect.Parameter.empty


def test_web_exporter_keeps_daily_holdings_public_entrypoint_stable() -> None:
    from web import exporter

    signature = inspect.signature(exporter.build_daily_holdings_payload)
    parameters = signature.parameters

    assert list(parameters) == ["artifacts", "initial_asset_hint"]
    assert parameters["artifacts"].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
    assert parameters["artifacts"].default is inspect.Parameter.empty
    assert parameters["initial_asset_hint"].kind is inspect.Parameter.KEYWORD_ONLY
    assert parameters["initial_asset_hint"].default is None
    assert "build_daily_holdings_payload" in exporter.__all__
