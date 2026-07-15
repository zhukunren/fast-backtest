from __future__ import annotations

from pathlib import Path

from tests.test_import_boundaries import _assert_no_forbidden_import_prefixes

ROOT = Path(__file__).resolve().parents[1]


def test_domain_layers_do_not_depend_on_application_entrypoints() -> None:
    _assert_no_forbidden_import_prefixes(
        base_dirs=("backtest", "data", "strategies", "strategy_library", "trading"),
        forbidden_prefixes=("app", "web"),
    )


def test_application_layer_does_not_depend_on_integrations() -> None:
    _assert_no_forbidden_import_prefixes(
        base_dirs=("app",),
        forbidden_prefixes=("integrations",),
    )


def test_application_layer_does_not_depend_on_tool_entrypoints() -> None:
    _assert_no_forbidden_import_prefixes(
        base_dirs=("app",),
        forbidden_prefixes=("tools",),
    )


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
    forbidden_tokens = (
        "portfolio.engine",
        "engine_id",
        "is_slot_like_portfolio_engine",
        "normalize_portfolio_engine",
    )
    violations: list[str] = []
    for relative_dir in ("backtest/netvalue", "backtest/evaluation"):
        base = ROOT / relative_dir
        for path in sorted(base.rglob("*.py"), key=lambda item: str(item).casefold()):
            text = path.read_text(encoding="utf-8")
            found = [token for token in forbidden_tokens if token in text]
            if found:
                violations.append(f"{path.relative_to(ROOT)} -> {found}")

    assert violations == []
