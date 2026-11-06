from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tools.retired_panel_path_gate import scan as scan_retired_panel_paths

ROOT = Path(__file__).resolve().parents[1]
PRODUCTION_ROOTS = ("app", "backtest", "config", "core", "data", "strategies", "strategy_library", "tools", "web")
RETIRED_MODULES = frozenset(
    {
        "backtest.engine_batch_panel",
        "backtest.market_rank",
        "backtest.signal.precheck",
        "backtest.signal.processor",
        "core.caching.price_data_cache",
        "core.caching.runtime_cache",
        "strategies.factory",
        "strategies.panel",
        "strategies.templates.runtime",
    }
)
RETIRED_FILES = tuple(
    ROOT / Path(*module.split(".")).with_suffix(".py") for module in sorted(RETIRED_MODULES, key=str.casefold)
)
RETIRED_RUNTIME_NAMES = frozenset(
    {
        "MarketDataView",
        "PriceDataCache",
        "RuntimeCache",
        "TemplateRuntime",
        "create_strategy_class",
        "create_template_runtime",
        "price_frames",
        "signal_frames",
    }
)
IDENTIFIER_ENFORCEMENT_ALLOWLIST = frozenset({"strategies/static_check.py"})

pytestmark = pytest.mark.unit


def _production_python_files() -> tuple[Path, ...]:
    paths: list[Path] = []
    for root_name in PRODUCTION_ROOTS:
        base = ROOT / root_name
        for path in sorted(base.rglob("*.py"), key=lambda item: str(item).casefold()):
            relative = path.relative_to(ROOT).as_posix()
            if "/tests/" in f"/{relative}/" or "/web_cache/" in f"/{relative}/" or relative.startswith("web/data/"):
                continue
            paths.append(path)
    return tuple(sorted(paths, key=lambda item: str(item).casefold()))


def _imported_modules(tree: ast.AST) -> set[str]:
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def _call_name(node: ast.Call) -> str:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return ""


def test_retired_panel_runtime_modules_are_deleted() -> None:
    assert [path for path in RETIRED_FILES if path.exists()] == []


def test_production_import_graph_and_identifiers_do_not_restore_retired_paths() -> None:
    failures: list[str] = []
    for path in _production_python_files():
        relative = path.relative_to(ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
        retired_imports = sorted(_imported_modules(tree) & RETIRED_MODULES, key=str.casefold)
        if retired_imports:
            failures.append(f"{relative}: retired imports={retired_imports}")
        if relative in IDENTIFIER_ENFORCEMENT_ALLOWLIST:
            continue
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        names.update(node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute))
        retired_names = sorted(names & RETIRED_RUNTIME_NAMES, key=str.casefold)
        if retired_names:
            failures.append(f"{relative}: retired identifiers={retired_names}")
    assert failures == []


def test_runtime_configuration_has_no_fast_pipeline_selector() -> None:
    failures: list[str] = []
    for relative in ("config/config.ini", "config/config.example.ini"):
        path = ROOT / relative
        text = path.read_text(encoding="utf-8").casefold()
        if "fast_pipeline" in text:
            failures.append(relative)
    assert failures == []


def test_production_guardrail_calls_do_not_restore_signal_dataframes() -> None:
    failures: list[str] = []
    for path in _production_python_files():
        relative = path.relative_to(ROOT).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                continue
            value = node.value
            if not isinstance(value, ast.Call) or _call_name(value) != "apply_guardrails":
                continue
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            valid = len(targets) == 1 and isinstance(targets[0], (ast.Tuple, ast.List)) and len(targets[0].elts) == 3
            if not valid:
                failures.append(
                    f"{relative}:{getattr(node, 'lineno', '?')}: "
                    "apply_guardrails must be returned or unpacked as buy_raw/sell_raw/frame"
                )
    assert failures == []


def test_panel_native_retirement_gate_passes() -> None:
    assert scan_retired_panel_paths(ROOT) == ()


def test_retirement_scope_keeps_configured_drafts_and_explicit_diagnostics(tmp_path: Path) -> None:
    frame = tmp_path / "strategies/frame_compute.py"
    frame.parent.mkdir(parents=True)
    frame.write_text(
        "def compute_feature_batch(panel, builder): return builder(panel)\n"
        "def compute_signal_batch(panel, builder): return builder(panel)\n",
        encoding="utf-8",
    )
    draft = tmp_path / "strategy_library/generated/changing.py"
    draft.parent.mkdir(parents=True)
    draft.write_text(
        "class Strategy:\n    def compute_signals(self, panel):\n        return panel.stock_slice(0)\n",
        encoding="utf-8",
    )
    assert scan_retired_panel_paths(tmp_path) == ()
    assert any("stock_slice" in item for item in scan_retired_panel_paths(tmp_path, include_drafts=True))
    config = tmp_path / "config/config.ini"
    config.parent.mkdir()
    config.write_text("[strategy]\nmodule = strategy_library.generated.changing\n", encoding="utf-8")
    assert any("stock_slice" in item for item in scan_retired_panel_paths(tmp_path))


def test_retirement_gate_rejects_frame_builder_loops_and_multiple_calls(tmp_path: Path) -> None:
    frame_path = tmp_path / "strategies" / "frame_compute.py"
    frame_path.parent.mkdir(parents=True)
    frame_path.write_text(
        """
def compute_feature_batch(panel, builder):
    first = builder(panel)
    return builder(first)

def compute_signal_batch(panel, builder):
    return panel
""".lstrip(),
        encoding="utf-8",
    )

    failures = scan_retired_panel_paths(tmp_path)

    assert any("compute_feature_batch must call builder exactly once; got 2" in item for item in failures)
    assert any("compute_signal_batch must call builder exactly once; got 0" in item for item in failures)


def test_retirement_gate_rejects_panel_mode_and_stock_slice_formula_calls(tmp_path: Path) -> None:
    frame_path = tmp_path / "strategies" / "frame_compute.py"
    frame_path.parent.mkdir(parents=True)
    frame_path.write_text(
        """
def compute_feature_batch(panel, builder):
    return builder(panel)

def compute_signal_batch(panel, builder):
    return builder(panel)
""".lstrip(),
        encoding="utf-8",
    )
    strategy_path = tmp_path / "strategy_library" / "bad_panel.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(
        """
class Strategy:
    STRATEGY_META = {"execution_mode": "panel"}

    def _compute_stock_features(self, panel):
        return panel

    def _compute_stock_signals(self, panel):
        return panel

    def compute_features(self, panel):
        return compute_feature_batch(panel, build, panel_mode=True)

    def compute_signals(self, panel):
        return build(panel.stock_slice(0))
""".lstrip(),
        encoding="utf-8",
    )

    failures = scan_retired_panel_paths(tmp_path)

    assert any("panel_mode is retired" in item for item in failures)
    assert any("stock_slice is retired" in item for item in failures)
    assert any("retired helper '_compute_stock_features'" in item for item in failures)
    assert any("retired helper '_compute_stock_signals'" in item for item in failures)


def test_retirement_gate_rejects_unresolved_and_cross_module_private_helpers(tmp_path: Path) -> None:
    frame_path = tmp_path / "strategies" / "frame_compute.py"
    frame_path.parent.mkdir(parents=True)
    frame_path.write_text(
        """
def compute_feature_batch(panel, builder):
    return builder(panel)

def compute_signal_batch(panel, builder):
    return builder(panel)
""".lstrip(),
        encoding="utf-8",
    )
    strategy_path = tmp_path / "strategy_library" / "bad_private_helper.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(
        """
class Strategy:
    STRATEGY_META = {"execution_mode": "panel"}

    def compute_features(self, panel):
        return _add_features(preprocess_ohlcv(panel))

    def compute_signals(self, panel):
        return shared_strategy._compute_panel_signals(panel)
""".lstrip(),
        encoding="utf-8",
    )

    failures = scan_retired_panel_paths(tmp_path)

    assert any("removed private helper call '_add_features' is forbidden" in item for item in failures)
    assert any("panel strategy cannot call the single-stock preprocess_ohlcv helper" in item for item in failures)
    assert any(
        "cross-module private helper call shared_strategy._compute_panel_signals is forbidden" in item
        for item in failures
    )


def test_retirement_gate_rejects_stage_fallback_and_framework_output_ownership(tmp_path: Path) -> None:
    frame_path = tmp_path / "strategies" / "frame_compute.py"
    frame_path.parent.mkdir(parents=True)
    frame_path.write_text(
        """
def compute_feature_batch(panel, builder):
    return builder(panel)

def compute_signal_batch(panel, builder):
    return builder(panel)
""".lstrip(),
        encoding="utf-8",
    )
    strategy_path = tmp_path / "strategy_library" / "bad_stage_ownership.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(
        """
STRATEGY_META = {
    "execution_mode": "panel",
    "cross_section_specs": [{
        "source_col": "mf_score",
        "method": "rank",
        "output_col": "market_rank",
        "pct_col": "market_pct_rank",
        "count_col": "market_rank_count",
        "ascending": False,
    }, {
        "source_col": "mf_is_up",
        "output_col": "market_pos_ratio",
        "method": "mean",
    }],
}

def _add_features(panel):
    panel["market_rank"] = 1
    panel["market_pos_ratio"] = 1.0
    return panel

def _compute_panel_signals(panel):
    return _add_features(panel)

class Strategy:
    STRATEGY_META = STRATEGY_META
""".lstrip(),
        encoding="utf-8",
    )

    failures = scan_retired_panel_paths(tmp_path)

    assert any("removed private helper '_add_features' cannot be defined" in item for item in failures)
    assert any("signal stage cannot call feature builder '_add_features'" in item for item in failures)
    assert any("framework-owned market column 'market_rank'" in item for item in failures)
    assert any("framework-owned market column 'market_pos_ratio'" in item for item in failures)


def test_retirement_gate_parses_output_specs_without_literal_entire_meta(tmp_path: Path) -> None:
    frame_path = tmp_path / "strategies" / "frame_compute.py"
    frame_path.parent.mkdir(parents=True)
    frame_path.write_text(
        """
def compute_feature_batch(panel, builder):
    return builder(panel)

def compute_signal_batch(panel, builder):
    return builder(panel)
""".lstrip(),
        encoding="utf-8",
    )
    strategy_path = tmp_path / "strategy_library" / "bad_nonliteral_meta.py"
    strategy_path.parent.mkdir(parents=True)
    strategy_path.write_text(
        """
PARAMS = {"window": 20}
STRATEGY_META = {
    "execution_mode": "panel",
    "runtime_parameters": dict(PARAMS),
    "cross_section_specs": [{
        "source_col": "mf_is_up",
        "output_col": "market_pos_ratio",
        "method": "mean",
    }],
}

def _compute_panel_features(panel):
    panel["market_pos_ratio"] = 1.0
    return panel

def _compute_panel_signals(panel):
    panel["buy_signal"] = SIGNAL_COL_BUY
    return panel

class Strategy:
    STRATEGY_META = STRATEGY_META
""".lstrip(),
        encoding="utf-8",
    )

    failures = scan_retired_panel_paths(tmp_path)

    assert any("framework-owned market column 'market_pos_ratio'" in item for item in failures)
    assert any("framework-owned market column 'buy_signal'" in item for item in failures)
    assert any("framework signal identifier 'SIGNAL_COL_BUY'" in item for item in failures)
