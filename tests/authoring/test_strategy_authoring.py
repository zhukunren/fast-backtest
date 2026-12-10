from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from backtest.engines.contracts import resolve_execution
from backtest.panel_native import ColumnStore, PanelView, PricePanel, apply_cross_section
from strategies.authoring import (
    capability_payload,
    check_strategy_path,
    list_capabilities,
    resolve_capabilities,
    scaffold_strategy,
)
from strategies.authoring import scaffold as scaffold_module
from strategies.descriptor import LoadedStrategyDescriptor
from strategies.spec import get_strategy_spec
from strategies.timing import INDEX_TIMING_COLUMNS

pytestmark = pytest.mark.unit


def _scaffold(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, **kwargs) -> tuple[dict[str, object], Path]:
    generated = tmp_path / "strategy_library" / "generated"
    monkeypatch.setattr(scaffold_module, "GENERATED_STRATEGY_DIR", generated)
    if "portfolio_engine" in kwargs or "run_mode" in kwargs:
        kwargs["execution"] = resolve_execution(kwargs.get("portfolio_engine"), kwargs.get("run_mode", "curve"))
    result = scaffold_strategy(name, **kwargs)
    return result, Path(result["path"])


def test_authoring_security_remains_blocking_when_ast_diagnostics_are_skipped(tmp_path: Path) -> None:
    path = tmp_path / "unsafe.py"
    path.write_text("import pathlib\n", encoding="utf-8")

    payload = check_strategy_path(path, profile="skipped")

    assert payload["ok"] is False
    assert payload["skipped"] is True
    assert payload["security"]["status"] == "fail"
    assert payload["blocking_issues"][0]["code"] == "strategy_security_failed"


def test_authoring_profiles_are_current_and_explicit() -> None:
    from strategies.authoring.checks import CHECK_PROFILES

    assert CHECK_PROFILES == ("draft", "promotion", "skipped")


def test_capability_registry_is_sorted_and_uses_current_panel_surfaces() -> None:
    capability_ids = list_capabilities()
    payload = capability_payload()

    assert capability_ids == tuple(sorted(capability_ids, key=str.casefold))
    assert {"time_series_rules", "panel_features", "panel_signals"} <= set(capability_ids)
    assert [item["id"] for item in payload["capabilities"]] == list(capability_ids)

    combined = repr(payload)
    assert "compute_features" in combined
    assert "compute_signals" in combined
    assert "FeatureBatch" in combined
    assert "SignalBatch" in combined
    assert "build_panel_features" not in combined
    assert "build_panel_signals" not in combined
    assert "build_market_features" not in combined
    assert "panel.use_signal_hook" not in combined
    assert "stock_feature_engine" not in combined

    runtime_payload = capability_payload(runtime_id="v1")
    records = {item["id"]: item for item in runtime_payload["capabilities"]}
    assert records["cross_section"]["runtime"]["status"] == "available"
    assert records["portfolio_construction"]["runtime"]["status"] == "unavailable"
    assert records["portfolio_construction"]["runtime"]["missing_capabilities"] == ["portfolio_construction"]

    dynamic_payload = capability_payload(
        "target_weight_decision",
        runtime_id="v1",
        portfolio_engine="target_weight",
        run_mode="curve",
        execution=resolve_execution("target_weight", "curve"),
    )
    assert dynamic_payload["runtime"]["status"] == "available"
    assert dynamic_payload["runtime"]["missing_capabilities"] == []
    assert dynamic_payload["requires_full_panel"] is True
    assert dynamic_payload["accepted_panel_sources"] == ["parquet"]
    assert dynamic_payload["required_input_columns"] == [
        "trade_date",
        "stock_code",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ]
    assert dynamic_payload["recipe"] == "strategies/templates/reference/target_weight.md"
    assert dynamic_payload["recipes"] == [
        "strategies/templates/reference/feedback.md",
        "strategies/templates/reference/target_weight.md",
    ]
    assess_payload = capability_payload(
        "target_weight_decision",
        runtime_id="v1",
        portfolio_engine="target_weight",
        run_mode="assess",
        execution=resolve_execution("target_weight", "assess"),
    )
    assert assess_payload["runtime"]["status"] == "available"


def test_capability_resolution_keeps_panel_execution_explicit() -> None:
    resolved = resolve_capabilities("panel", ["cross_section"])

    assert {"cross_section", "panel_features", "panel_signals"} <= set(resolved)
    market_rank = capability_payload("cross_section")
    assert market_rank["requires_full_panel"] is True
    assert market_rank["accepted_panel_sources"] == ["parquet"]

    with pytest.raises(ValueError, match="Cannot exclude required authoring capabilities"):
        resolve_capabilities("panel", excluded=["panel_signals"])


def test_dynamic_target_weight_resolution_removes_signal_capability_and_rejects_unsupported_addons() -> None:
    resolved = resolve_capabilities("panel", ["target_weight_decision"])

    assert {"panel_features", "portfolio_construction", "target_weight_decision"} <= set(resolved)
    assert "panel_signals" not in resolved
    with pytest.raises(ValueError, match="cannot be combined with panel_signals"):
        resolve_capabilities("panel", ["target_weight_decision", "panel_signals"])
    with pytest.raises(ValueError, match="does not yet support capabilities"):
        resolve_capabilities("rule", ["target_weight_decision", "index_timing"])


def test_rule_profile_can_request_market_rank_without_switching_authoring_profile() -> None:
    resolved = resolve_capabilities("rule", ["cross_section"])

    assert {"cross_section", "time_series_rules"} <= set(resolved)
    assert "panel_features" not in resolved
    assert "panel_signals" not in resolved


@pytest.mark.parametrize("profile", ["rule", "factor", "panel"])
def test_scaffold_profiles_emit_their_declared_authoring_path(
    profile: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, path = _scaffold(tmp_path, monkeypatch, f"candidate_{profile}", profile=profile)
    source = path.read_text(encoding="utf-8")

    assert result["manifest"]["profile"] == profile
    assert result["manifest"]["registry_version"] == "2.0"
    assert "'strategy_contract_version': '2.0'" in source
    assert "'execution_mode': 'panel'" in source
    assert "'feature_scope': 'stock'" in source
    assert "class Strategy(BaseStrategy):" in source
    assert "def compute_features(" in source
    assert "def compute_signals(" in source
    assert "trade_function" not in source
    assert "build_market_features" not in source
    assert "create_template_runtime" not in source
    assert "create_strategy_class" not in source
    assert "_RUNTIME" not in source
    if profile == "panel":
        assert "market_feature_sources" not in source
        assert "stock_feature_engine" not in source
        assert "return _compute_features(panel)" in source
        assert "return _compute_signals(panel)" in source
    else:
        assert "compute_feature_batch(" in source
        assert "compute_signal_batch(" in source
        assert 'groupby("stock_code", sort=False)' in source
    compile(source, str(path), "exec")


def test_index_timing_defaults_request_only_stable_akshare_ohlcv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, path = _scaffold(
        tmp_path, monkeypatch, "candidate_index_timing", profile="rule", capabilities=["index_timing"]
    )
    source = path.read_text(encoding="utf-8")

    assert "index_timing" in result["manifest"]["capabilities"]
    assert INDEX_TIMING_COLUMNS == ("trade_date", "close", "volume", "high", "low", "open")
    assert "'amount'" not in source


def test_scaffold_blocks_runtime_unavailable_capability_without_explicit_opt_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    generated = tmp_path / "strategy_library" / "generated"
    monkeypatch.setattr(scaffold_module, "GENERATED_STRATEGY_DIR", generated)

    with pytest.raises(ValueError, match="cannot execute selected capabilities"):
        scaffold_strategy("candidate_portfolio_schema", profile="rule", capabilities=["portfolio_construction"])

    result = scaffold_strategy(
        "candidate_portfolio_schema",
        profile="rule",
        capabilities=["portfolio_construction"],
        allow_unavailable_runtime=True,
    )

    assert result["manifest"]["runtime_id"] == "v1"
    assert result["manifest"]["runtime_unavailable_capabilities"] == {
        "portfolio_construction": ["portfolio_construction"]
    }


@pytest.mark.parametrize("profile", ["rule", "factor", "panel"])
@pytest.mark.parametrize("run_mode", ["curve", "assess"])
def test_dynamic_target_weight_scaffold_has_no_signal_or_slot_contract(
    profile: str, run_mode: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, path = _scaffold(
        tmp_path,
        monkeypatch,
        f"dynamic_{profile}",
        profile=profile,
        capabilities=["target_weight_decision"],
        portfolio_engine="target_weight",
        run_mode=run_mode,
    )
    source = path.read_text(encoding="utf-8")

    assert result["manifest"]["portfolio_engine"] == "target_weight"
    assert result["manifest"]["run_mode"] == run_mode
    assert result["manifest"]["runtime_unavailable_capabilities"] == {}
    assert "'mode': 'target_weight'" in source
    assert "'allocation_method': 'custom'" in source
    assert "FEATURE_GRAPH" not in source
    assert "build_shared_panel_feature_graph" not in source
    assert "def compute_features(" in source
    assert "def build_target_weights(" in source
    assert "def compute_signals(" not in source
    assert "portfolio_num_j" not in source
    assert "portfolio_num_i" not in source
    assert "sort_spec" not in source
    assert check_strategy_path(path)["ok"] is True
    compile(source, str(path), "exec")
    namespace: dict[str, object] = {"__name__": f"tests.dynamic_scaffold_{profile}"}
    exec(compile(source, str(path), "exec"), namespace)
    strategy_type = namespace["Strategy"]
    descriptor = LoadedStrategyDescriptor.build(
        module_path=f"tests.dynamic_scaffold_{profile}", strategy=strategy_type()
    )
    assert descriptor.plan.uses_target_weights
    assert descriptor.plan.feature_plan is not None


def test_dynamic_target_weight_scaffold_remains_unavailable_without_explicit_engine_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    generated = tmp_path / "strategy_library" / "generated"
    monkeypatch.setattr(scaffold_module, "GENERATED_STRATEGY_DIR", generated)

    with pytest.raises(ValueError, match="cannot execute selected capabilities"):
        scaffold_strategy("dynamic_unbound", profile="panel", capabilities=["target_weight_decision"])


def test_scaffold_normalizes_the_standard_runtime_identifier(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result, _path = _scaffold(tmp_path, monkeypatch, "candidate_normalized_runtime", runtime_id=" V1 ")

    assert result["manifest"]["runtime_id"] == "v1"


def _market_rank_panel() -> pd.DataFrame:
    dates = pd.to_datetime(["2025-01-02", "2025-01-03"])
    rows: list[dict[str, object]] = []
    for code, offset in (("000001.SZ", 0.0), ("000002.SZ", 10.0)):
        for index, trade_date in enumerate(dates):
            close = 10.0 + offset + index
            rows.append(
                {
                    "trade_date": trade_date,
                    "stock_code": code,
                    "open": close - 0.2,
                    "high": close + 0.5,
                    "low": close - 0.5,
                    "close": close,
                    "volume": 1000.0 + index,
                }
            )
    return pd.DataFrame(rows)


def _configure_market_rank(namespace: dict[str, object]) -> None:
    meta = namespace["STRATEGY_META"]
    assert isinstance(meta, dict)
    meta["cross_section_specs"] = [
        {
            "source_col": "alpha",
            "method": "rank",
            "output_col": "alpha_rank",
            "pct_col": "alpha_pct_rank",
            "count_col": "alpha_rank_count",
            "ascending": False,
        }
    ]


def _execute_scaffold(source: str, *, module_name: str) -> dict[str, object]:
    namespace: dict[str, object] = {"__name__": module_name}
    exec(compile(source, f"<{module_name}>", "exec"), namespace)
    _configure_market_rank(namespace)
    return namespace


def _rank_completed_features(namespace: dict[str, object], frame: pd.DataFrame) -> tuple[pd.DataFrame, ColumnStore]:
    strategy_type = namespace["Strategy"]
    get_strategy_spec(module=strategy_type)
    normalized = frame.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    panel = PricePanel.from_frame(normalized)
    store = ColumnStore(panel)
    strategy = strategy_type()
    store.register_features(strategy.compute_features(PanelView(panel, store)))
    apply_cross_section(panel, store, strategy_type.STRATEGY_META["cross_section_specs"])
    return panel.quote_store(store.columns).to_frame(), store


def test_panel_market_rank_scaffold_executes_direct_full_panel_sequence() -> None:
    capabilities = resolve_capabilities("panel", ["cross_section"])
    source = scaffold_module._render_strategy("candidate_panel_rank", "panel", capabilities)
    source = source.replace(
        """    raise NotImplementedError(
        "__REQUIRED__: return causal aligned feature arrays without changing the panel"
    )""",
        """    return FeatureBatch(
        columns={"alpha": np.asarray(panel.column("close"), dtype=float).copy()}
    )""",
    ).replace(
        """    raise NotImplementedError(
        "__REQUIRED__: return aligned raw buy/sell arrays and candidate-priority columns"
    )""",
        """    rank = np.asarray(panel.column("alpha_rank"), dtype=float)
    return SignalBatch(
        buy_raw=rank == 1,
        sell_raw=np.zeros(panel.row_count, dtype=bool),
        columns={"candidate_priority": -rank.copy()},
    )""",
    )
    namespace = _execute_scaffold(source, module_name="candidate_panel_rank")
    strategy = namespace["Strategy"]()
    panel = _market_rank_panel().sample(frac=1.0, random_state=20260805).reset_index(drop=True)
    expected_keys = (
        panel.sort_values(["stock_code", "trade_date"], kind="mergesort")
        .reset_index(drop=True)
        .loc[:, ["trade_date", "stock_code"]]
    )

    ranked, store = _rank_completed_features(namespace, panel)
    price_panel = PricePanel.from_frame(ranked.loc[:, list(_market_rank_panel().columns)])
    signal_store = ColumnStore(price_panel)
    for name in ("alpha", "alpha_rank", "alpha_pct_rank", "alpha_rank_count"):
        signal_store.register(name, ranked[name].to_numpy(copy=True), owner="test")
    signals = strategy.compute_signals(PanelView(price_panel, signal_store))

    pd.testing.assert_frame_equal(ranked.loc[:, ["trade_date", "stock_code"]], expected_keys)
    assert "alpha" in store.names
    assert set(ranked["alpha_rank"]) == {1, 2}
    assert signals.buy_raw[ranked["alpha_rank"].eq(1).to_numpy()].all()
    assert not signals.buy_raw[ranked["alpha_rank"].eq(2).to_numpy()].any()


@pytest.mark.parametrize("profile", ["rule", "factor"])
def test_adapter_profiles_execute_complete_panel_market_sources_before_rank(profile: str) -> None:
    capabilities = resolve_capabilities(profile, ["cross_section"])
    source = scaffold_module._render_strategy(f"candidate_{profile}_rank", profile, capabilities)
    source = source.replace(
        '    raise NotImplementedError("__REQUIRED__: implement causal stock-local features on the complete panel")',
        """    out = df.copy()
    out["alpha"] = pd.to_numeric(out["close"], errors="coerce")
    return out""",
    ).replace(
        '    raise NotImplementedError("__REQUIRED__: implement a causal factor_value column on the complete panel")',
        """    out = df.copy()
    out["factor_value"] = pd.to_numeric(out["close"], errors="coerce")
    out["alpha"] = out["factor_value"]
    return out""",
    )
    namespace = _execute_scaffold(source, module_name=f"candidate_{profile}_rank")
    feature_name = "factor_engine" if profile == "factor" else "feature_engine"
    feature_engine = namespace[feature_name]
    calls = []

    def counted(frame):
        calls.append(len(frame))
        return feature_engine(frame)

    namespace[feature_name] = counted
    entry_name = "factor_entry_exit_rules" if profile == "factor" else "entry_exit_rules"
    namespace[entry_name] = lambda frame: (frame["alpha_rank"].eq(1), frame["alpha_rank"].gt(1))
    if profile == "rule":
        namespace["priority_score"] = lambda frame: -frame["alpha_rank"]
    ranked, store = _rank_completed_features(namespace, _market_rank_panel())
    buy, sell, output = namespace["_compute_panel_signals"](ranked)

    assert calls == [4]
    assert buy.equals(ranked["alpha_rank"].eq(1))
    assert sell.equals(ranked["alpha_rank"].gt(1))
    pd.testing.assert_frame_equal(output.loc[:, ranked.columns], ranked, check_exact=True)
    assert "_compute_panel_features" in source
    assert "compute_feature_batch(" in source
    assert ranked.groupby("stock_code", sort=False)["alpha"].count().to_dict() == {"000001.SZ": 2, "000002.SZ": 2}
    assert "alpha" in store.names
    assert set(ranked["alpha_rank"]) == {1, 2}


def test_scaffold_refuses_implicit_overwrite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _result, path = _scaffold(tmp_path, monkeypatch, "candidate_alpha")

    with pytest.raises(FileExistsError):
        scaffold_strategy("candidate_alpha")

    assert path.is_file()


@pytest.mark.parametrize("profile", ["rule", "factor", "panel"])
@pytest.mark.parametrize(
    "requested", [[], ["index_timing"], ["board_timing"], ["board_membership"], ["index_timing", "board_timing"]]
)
def test_scaffold_only_renders_selected_timing_hooks(profile, requested):
    source = scaffold_module._render_strategy("selected_timing", profile, resolve_capabilities(profile, requested))
    namespace = {"__name__": "selected_timing"}
    exec(compile(source, "selected_timing.py", "exec"), namespace)
    strategy = namespace["Strategy"]()
    for capability, hook, wrapper in (
        ("index_timing", "build_index_timing_signal", "build_time_ok"),
        ("board_timing", "build_board_timing_signal", "build_board_time_ok"),
    ):
        assert (hook in namespace) is (capability in requested)
        assert hasattr(strategy, wrapper) is (capability in requested)
    assert "STRATEGY_LIMITS" not in namespace
    assert "STRATEGY_LIMITS" not in type(strategy).__dict__
    assert strategy.STRATEGY_LIMITS == {}
    if profile == "panel" and not set(requested) & {"index_timing", "board_timing"}:
        assert "import pandas" not in source


def test_workspace_draft_scaffold_has_an_independent_output_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    draft_dir = tmp_path / "workspace" / "strategy_drafts"
    monkeypatch.setattr(scaffold_module, "LOCAL_DRAFT_DIR", draft_dir)
    _, generated = _scaffold(tmp_path, monkeypatch, "local_probe", profile="rule")

    result = scaffold_strategy("local_probe", profile="rule", workspace_draft=True)
    draft = Path(result["path"])
    assert draft == draft_dir / "local_probe.py"
    assert result["module"] == "workspace.strategy_drafts.local_probe"
    assert draft.read_bytes() == generated.read_bytes()

    with pytest.raises(FileExistsError):
        scaffold_strategy("local_probe", profile="rule", workspace_draft=True)
    with pytest.raises(ValueError, match="must stay inside"):
        scaffold_strategy("local_probe", profile="rule", output_path=generated, workspace_draft=True)


def test_cli_draft_supports_the_workspace_relative_path(tmp_path, monkeypatch, capsys):
    import json

    from tools import codex_strategy

    draft = tmp_path / "workspace/strategy_drafts"
    monkeypatch.setattr(scaffold_module, "LOCAL_DRAFT_DIR", draft)
    assert (
        codex_strategy.main(
            [
                "scaffold",
                "--draft",
                "--name",
                "cli_probe",
                "--output",
                "workspace/strategy_drafts/cli_probe.py",
                "--json",
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["module"] == "workspace.strategy_drafts.cli_probe"
    assert Path(result["path"]) == draft / "cli_probe.py"


def test_failed_force_replacement_preserves_the_previous_source(tmp_path, monkeypatch):
    directory = tmp_path / "workspace" / "strategy_drafts"
    directory.mkdir(parents=True)
    target = directory / "local_probe.py"
    target.write_text("# saved source\n", encoding="utf-8")
    monkeypatch.setattr(scaffold_module, "LOCAL_DRAFT_DIR", directory)

    def failed_replace(self, destination):
        assert destination == target and self.read_bytes()
        raise OSError("source is busy")

    monkeypatch.setattr(Path, "replace", failed_replace)
    with pytest.raises(OSError, match="source is busy"):
        scaffold_strategy("local_probe", workspace_draft=True, force=True)
    assert target.read_text(encoding="utf-8") == "# saved source\n"
    assert sorted(directory.iterdir(), key=lambda path: path.name.casefold()) == [target]
