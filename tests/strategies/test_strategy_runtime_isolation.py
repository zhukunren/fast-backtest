from __future__ import annotations

import ast
import importlib.util
import json
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.offline_smoke_service import build_offline_smoke_panel, materialize_offline_smoke_data
from backtest.engines.decision_program_executor import DecisionProgramExecutor
from core.caching.plan_cache import ExecutionCache
from core.panel_native import PricePanel
from strategies.api import LoadedStrategyDescriptor, load_strategy_descriptor
from strategies.authoring import resolve_capabilities
from strategies.authoring.scaffold import _render_strategy
from tests.support.cache_fixtures import make_node_key
from tools.agent_strategy_backtest import run_agent_strategy_backtest

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "template", ["iterative_template", "template", "factor_template", "native_feature_graph_template"]
)
def test_unmodified_templates_run_the_formal_backtest_chain(template, tmp_path, monkeypatch):
    _formal_run(f"strategies.templates.{template}", tmp_path, monkeypatch)


def _formal_run(module, tmp_path, monkeypatch):
    root = tmp_path / "run" / "runtime"
    materialize_offline_smoke_data(root)
    panel = root / "panel.parquet"
    build_offline_smoke_panel(root, panel)
    monkeypatch.setenv("LOCAL_DATA_DIR", str(root))
    monkeypatch.setenv("ALLOW_UNSAFE_STRATEGY_PATH", "1")
    monkeypatch.setattr(
        "data.akshare_source.read_index_daily_from_akshare",
        lambda *args, **kwargs: pytest.fail("formal template test must remain offline"),
    )
    result = run_agent_strategy_backtest(
        module_or_path=module,
        start_time="20250102",
        end_time="20250331",
        output_dir=tmp_path / "run",
        panel_path=str(panel),
        allow_outside_generated=True,
    )
    summary = json.loads((tmp_path / "run" / "summary.json").read_text(encoding="utf-8"))
    assert result["ok"] and summary["status"] == "completed", result.get("reason", result)
    # Neutral/warm-up-only templates legitimately produce an empty result.
    assert summary["metrics"]["mode"] in {"curve", ""}
    assert summary["stages"]["framework"]["status"] == "pass"
    assert Path(summary["artifacts"]["compiled_plan_path"]).is_file()
    return result


@pytest.mark.parametrize("profile", ["rule", "factor", "panel"])
def test_completed_scaffolds_run_formal_chain_without_manual_graph_wiring(profile, tmp_path, monkeypatch):
    source = _render_strategy(f"formal_{profile}", profile, resolve_capabilities(profile))
    replacements = {
        "feature_engine": "return df.copy()",
        "factor_engine": 'out = df.copy()\nout["factor_value"] = out["close"] - out["open"]\nreturn out',
        "entry_exit_rules": 'return (df["close"] > df["open"]), (df["close"] < df["open"])',
        "factor_entry_exit_rules": 'return df["factor_value"].gt(0), df["factor_value"].lt(0)',
        "priority_score": 'return df["close"] - df["open"]',
        "_compute_features": 'return FeatureBatch(columns={"local_score": panel.column("close") - panel.column("open")})',
        "_compute_signals": 'score = panel.column("local_score")\nreturn SignalBatch(buy_raw=score > 0, sell_raw=score < 0, columns={"candidate_priority": score.copy()})',
    }
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in replacements:
            node.body = ast.parse(replacements[node.name]).body
    path = tmp_path / f"formal_{profile}.py"
    path.write_text(ast.unparse(ast.fix_missing_locations(tree)), encoding="utf-8")
    monkeypatch.setattr("app.agent_backtest_service.ROOT", tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    result = _formal_run(str(path), tmp_path, monkeypatch)
    assert result["metrics"]["actual_segment_trade_count"] > 0


_SOURCE = """
from strategies.api import BaseStrategy, FeatureBatch, SignalBatch, build_shared_panel_feature_graph
STRATEGY_META = {"strategy_contract_version":"2.0", "execution_mode":"panel", "feature_scope":"stock", "sort_spec":["-score"], "portfolio_num_j":2, "portfolio_num_i":3}
CALLS = 0
SCALE = 2.0
def local_formula(values):
    return values * SCALE
class Strategy(BaseStrategy):
    STRATEGY_META = STRATEGY_META
    def compute_features(self, panel):
        global CALLS
        CALLS += 1
        return FeatureBatch(columns={"score": local_formula(panel.column("close"))})
    def compute_signals(self, panel):
        score = panel.column("score")
        return SignalBatch(buy_raw=score > 0, sell_raw=score < 0, columns={})
Strategy.FEATURE_GRAPH = build_shared_panel_feature_graph(Strategy, graph_id="deliberately_identical", input_names=("close",), output_names=("score",))
"""


def _load_owned(tmp_path, monkeypatch, name, source=_SOURCE):
    path = tmp_path / f"{name}.py"
    path.write_text(source, encoding="utf-8")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    # Compile exact source, avoiding timestamp-based .pyc reuse during edit tests.
    exec(compile(source, str(path), "exec"), module.__dict__)
    return module, LoadedStrategyDescriptor.build(module_path=name, module=module, strategy=module.Strategy())


def _run_features(descriptor, cache):
    panel = PricePanel.from_frame(
        pd.DataFrame(
            {
                "stock_code": ["300001.SZ"] * 3,
                "trade_date": pd.bdate_range("2024-01-02", periods=3),
                "close": [10.0, 11.0, 12.0],
            }
        )
    )
    key = make_node_key("fixture")
    identity = {name: getattr(key, name) for name in ("snapshot_identity", "row_space_identity", "window")}
    # The production executor must overwrite this untrusted, identical owner.
    identity["strategy_identity"] = dict(key.strategy_identity)
    executor = DecisionProgramExecutor(
        descriptor=descriptor,
        strategy=descriptor.strategy,
        spec=descriptor.spec,
        profile_timing=False,
        timings={},
        execution_cache=cache,
        node_cache_identity=identity,
    )
    return executor.compute_features(panel).column("score")


def test_distinct_strategies_cannot_share_identical_nodes_or_result_storage(tmp_path, monkeypatch):
    first, a = _load_owned(tmp_path, monkeypatch, "isolated_a")
    second, b = _load_owned(tmp_path, monkeypatch, "isolated_b")
    cache = ExecutionCache()
    left = _run_features(a, cache)
    right = _run_features(b, cache)
    assert first.CALLS == second.CALLS == 1
    assert cache.stats()["node_hits"] == 0
    assert not np.shares_memory(left, right)
    np.testing.assert_array_equal(left, right)
    _run_features(a, cache)
    assert first.CALLS == 1 and cache.stats()["node_hits"] == 1


def test_standard_graph_nodes_cannot_hit_another_strategy_cache(tmp_path, monkeypatch):
    # This reproduces the original bug: standard nodes have identical kernel
    # hashes across modules, unlike the module-aware custom-hook adapter.
    source = (
        _SOURCE[: _SOURCE.index("Strategy.FEATURE_GRAPH")]
        + """
from strategies.api import SharedFeatureGraph, SharedFeatureNodeSpec, SharedFeatureRef, SharedBaseRef
graph = SharedFeatureGraph()
graph.add_node(SharedFeatureNodeSpec(node_id="score", operation_id="multiply_scalar",
    inputs=(SharedBaseRef("close"),), output=SharedFeatureRef("score", node_id="score"),
    params={"scalar": 2.0}))
Strategy.FEATURE_GRAPH = graph
"""
    )
    _, a = _load_owned(tmp_path, monkeypatch, "standard_a", source)
    _, b = _load_owned(tmp_path, monkeypatch, "standard_b", source)
    assert a.plan.shared_plan.graph_hash == b.plan.shared_plan.graph_hash
    cache = ExecutionCache()
    left, right = _run_features(a, cache), _run_features(b, cache)
    assert cache.stats()["node_computations"] == 2
    assert cache.stats()["node_hits"] == 0
    assert not np.shares_memory(left, right)
    np.testing.assert_array_equal(left, right)
    _run_features(a, cache)
    assert cache.stats()["node_computations"] == 2 and cache.stats()["node_hits"] == 1


def test_explicit_invalid_graph_never_falls_back_to_hook(tmp_path, monkeypatch):
    source = _SOURCE.replace('output_names=("score",)', 'output_names=("missing_column",)')
    _, descriptor = _load_owned(tmp_path, monkeypatch, "bad_graph", source)
    with pytest.raises(Exception, match="do not match declared"):
        _run_features(descriptor, ExecutionCache())


def test_compiled_hook_retains_panel_column_ownership_checks(tmp_path, monkeypatch):
    from core.exceptions import StrategyError

    source = _SOURCE[: _SOURCE.index("Strategy.FEATURE_GRAPH")].replace(
        'columns={"score": local_formula(panel.column("close"))}',
        'columns={"close": local_formula(panel.column("close"))}',
    )
    _, descriptor = _load_owned(tmp_path, monkeypatch, "overwrite_input", source)
    with pytest.raises(StrategyError, match="overwrite|reserved|base|panel"):
        _run_features(descriptor, ExecutionCache())


@pytest.mark.parametrize("edit", ["helper", "parameter", "contract"])
def test_same_strategy_edits_invalidate_full_module_cache_identity(tmp_path, monkeypatch, edit):
    first, a = _load_owned(tmp_path, monkeypatch, "edited_strategy")
    cache = ExecutionCache()
    before = _run_features(a, cache)
    changed = {
        "helper": _SOURCE.replace("return values * SCALE", "return values * SCALE + 1.0"),
        "parameter": _SOURCE.replace("SCALE = 2.0", "SCALE = 3.0"),
        "contract": _SOURCE.replace('"portfolio_num_i":3', '"portfolio_num_i":4'),
    }[edit]
    second, b = _load_owned(tmp_path, monkeypatch, "edited_strategy", changed)
    after = _run_features(b, cache)
    assert first.CALLS == second.CALLS == 1
    assert a.plan.shared_plan.source_sha256 != b.plan.shared_plan.source_sha256
    assert cache.stats()["node_hits"] == 0
    expected = before + 1 if edit == "helper" else before * 1.5 if edit == "parameter" else before
    np.testing.assert_array_equal(after, expected)
    # The already-loaded version keeps its own immutable execution identity.
    np.testing.assert_array_equal(_run_features(a, cache), before)
    assert first.CALLS == 1


def test_unknown_source_disables_cache_without_disabling_execution(tmp_path, monkeypatch):
    module, descriptor = _load_owned(tmp_path, monkeypatch, "unknown_source")
    descriptor = replace(
        descriptor, plan=replace(descriptor.plan, shared_plan=replace(descriptor.plan.shared_plan, source_sha256=""))
    )
    cache = ExecutionCache()
    _run_features(descriptor, cache)
    _run_features(descriptor, cache)
    assert module.CALLS == 2
    assert cache.stats()["node_entries"] == 0


def test_formal_reload_preserves_old_globals_and_detects_same_size_edits(tmp_path, monkeypatch):
    path = tmp_path / "reload_owned.py"
    path.write_text(_SOURCE, encoding="utf-8")
    monkeypatch.setenv("ALLOW_UNSAFE_STRATEGY_PATH", "1")
    old = load_strategy_descriptor(str(path))
    cache = ExecutionCache()
    np.testing.assert_array_equal(_run_features(old, cache), [20, 22, 24])
    original_stat = path.stat()
    path.write_text(_SOURCE.replace("SCALE = 2.0", "SCALE = 3.0"), encoding="utf-8")
    import os

    os.utime(path, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
    new = load_strategy_descriptor(str(path))
    np.testing.assert_array_equal(_run_features(new, cache), [30, 33, 36])
    # Recompute without cache: old functions must still see their old globals.
    np.testing.assert_array_equal(_run_features(old, ExecutionCache()), [20, 22, 24])
    assert old.plan.shared_plan.source_sha256 != new.plan.shared_plan.source_sha256


def test_hook_plan_executes_once_and_validates_empty_batches(tmp_path, monkeypatch):
    source = _SOURCE[: _SOURCE.index("Strategy.FEATURE_GRAPH")]
    module, descriptor = _load_owned(tmp_path, monkeypatch, "hook_only", source)
    assert descriptor.plan.shared_plan.feature_plan.to_dict()["kind"] == "strategy_owned_panel_hook"
    cache = ExecutionCache()
    _run_features(descriptor, cache)
    assert module.CALLS == 1
    assert cache.stats()["node_entries"] == 0
    assert callable(load_strategy_descriptor("strategies.templates.iterative_template").plan.feature_plan.execute)


def test_published_strategy_loads_its_frozen_numeric_and_frame_imports():
    name = "codex_2021_now_intraday_repair_reclaim_3x2"
    descriptor = load_strategy_descriptor(f"strategy_library.published.{name}.strategy", reload_module=True)
    assert descriptor.spec.name == name


@pytest.mark.parametrize(
    "dependency",
    [
        "strategy_library.generated.other",
        "web.strategy_features.profiles",
        "strategy_library.builtin.common",
        "core.numerics.jit_dispatch",
    ],
)
def test_formal_loader_rejects_shared_formula_imports_before_execution(tmp_path, monkeypatch, dependency):
    path = tmp_path / "forbidden.py"
    path.write_text(
        f"from {dependency} import shared_formula\nraise RuntimeError('source executed')\n", encoding="utf-8"
    )
    monkeypatch.setenv("ALLOW_UNSAFE_STRATEGY_PATH", "1")
    with pytest.raises(ValueError, match="self-contained"):
        load_strategy_descriptor(str(path))


@pytest.mark.parametrize(
    "source",
    [
        "from strategies.api import load_strategy as delegate",
        "import strategies.api as api\napi.load_strategy_descriptor('other')",
    ],
)
def test_public_loader_cannot_be_used_to_delegate_strategy_formulas(tmp_path, monkeypatch, source):
    path = tmp_path / "delegating.py"
    path.write_text(source, encoding="utf-8")
    monkeypatch.setenv("ALLOW_UNSAFE_STRATEGY_PATH", "1")
    with pytest.raises(ValueError, match="self-contained"):
        load_strategy_descriptor(str(path))


def test_all_strategy_owners_keep_formulas_inside_their_own_module():
    from strategies.source_policy import find_strategy_dependency_issues

    root = Path(__file__).resolve().parents[2]
    violations = []
    from core.strategy_catalog import library_sources

    for path in library_sources(root / "strategy_library", include_experiments=True):
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        if any(isinstance(node, ast.ClassDef) and node.name == "Strategy" for node in tree.body):
            violations.extend(f"{path.relative_to(root)}: {issue}" for issue in find_strategy_dependency_issues(source))
    assert violations == []
