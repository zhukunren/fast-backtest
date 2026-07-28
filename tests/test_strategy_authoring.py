from __future__ import annotations

import ast
import json
import pprint
import re
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from strategies.authoring import (
    capability_payload,
    check_strategy_path,
    list_capabilities,
    resolve_capabilities,
    scaffold_strategy,
)
from strategies.authoring import scaffold as scaffold_module
from strategies.api import (
    AdvancedStrategySpec,
    AuxiliaryDataSpec,
    ReferenceSeriesSpec,
    load_strategy_descriptor,
    resolve_strategy_requirements,
)


pytestmark = pytest.mark.unit


EXPECTED_CAPABILITIES = {
    "cross_section_transforms",
    "point_in_time_data",
    "portfolio_construction",
    "position_policy",
    "reference_series",
    "research_contract",
    "time_series_rules",
    "extra_price_columns",
    "market_rank",
    "market_breadth",
    "market_passthrough",
    "index_timing",
    "board_membership",
    "board_timing",
    "nav_risk",
    "drawdown_risk",
    "panel_features",
    "panel_signals",
    "target_weight_decision",
    "typed_parameters",
}


def test_authoring_check_profiles_separate_diagnostics_from_promotion(tmp_path: Path) -> None:
    path = tmp_path / "candidate.py"
    path.write_text(
        '''
STRATEGY_META = {"sort_spec": ["-score"], "portfolio_num_j": 1, "portfolio_num_i": 1}

def trade_function(df):
    out = df.sort_values("trade_date").copy()
    out["score"] = 1.0
    return out

Strategy = object
''',
        encoding="utf-8",
    )

    draft = check_strategy_path(path, profile="draft")
    promotion = check_strategy_path(path, profile="promotion")

    assert draft["ok"] is True
    assert draft["diagnostics_ok"] is True
    assert draft["promotion_ready"] is False
    assert promotion["ok"] is False
    assert promotion["diagnostics_ok"] is False
    assert promotion["promotion_ready"] is False
    assert any(
        issue["code"] == "invalid_strategy_export"
        for issue in promotion["blocking_issues"]
    )


def test_authoring_check_security_is_hard_even_when_static_checks_are_skipped(
    tmp_path: Path,
) -> None:
    path = tmp_path / "unsafe.py"
    path.write_text("import pathlib\n", encoding="utf-8")

    payload = check_strategy_path(path, profile="skipped")

    assert payload["ok"] is False
    assert payload["skipped"] is True
    assert payload["security"]["status"] == "fail"
    assert payload["blocking_issues"][0]["code"] == "strategy_security_failed"


def test_draft_compile_error_is_diagnostic_until_the_runtime_stage(tmp_path: Path) -> None:
    path = tmp_path / "compile_bad.py"
    path.write_text("value = dict(key=1, key=2)\n", encoding="utf-8")

    payload = check_strategy_path(path, profile="draft")

    assert payload["ok"] is True
    assert payload["diagnostics_ok"] is False
    assert payload["compile"]["status"] == "fail"
    assert payload["security"]["status"] == "pass"


def _literal_assignment(source: str, name: str):
    tree = ast.parse(source)
    for node in tree.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if any(isinstance(target, ast.Name) and target.id == name for target in targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"missing assignment: {name}")


def _replace_literal_assignment(source: str, name: str, value: object) -> str:
    tree = ast.parse(source)
    for node in tree.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if not any(isinstance(target, ast.Name) and target.id == name for target in targets):
            continue
        original = ast.get_source_segment(source, node)
        assert original is not None
        replacement = f"{name} = {pprint.pformat(value, width=100, sort_dicts=False)}"
        return source.replace(original, replacement, 1)
    raise AssertionError(f"missing assignment: {name}")


def _scaffold(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, **kwargs):
    generated = tmp_path / "strategy_library" / "generated"
    monkeypatch.setattr(scaffold_module, "GENERATED_STRATEGY_DIR", generated)
    result = scaffold_strategy(name, **kwargs)
    return result, Path(result["path"]), generated


def test_capability_registry_is_versioned_machine_readable_and_sorted() -> None:
    capability_ids = list_capabilities()
    payload = capability_payload()

    assert capability_ids == tuple(sorted(capability_ids, key=str.casefold))
    assert set(capability_ids) == EXPECTED_CAPABILITIES
    assert payload["schema_version"]
    assert payload["registry_version"]
    assert [item["id"] for item in payload["capabilities"]] == list(capability_ids)
    assert set(payload["profiles"]) == {"rule", "factor", "panel"}

    required_keys = {
        "id",
        "profiles",
        "hooks",
        "author_hooks",
        "framework_surfaces",
        "meta_keys",
        "depends_on",
        "requires_any",
        "conflicts_with",
        "prerequisites",
        "recipe",
        "recipes",
    }
    for item in payload["capabilities"]:
        assert required_keys <= set(item)
        assert Path(item["recipe"]).is_file()
        assert all(Path(recipe).is_file() for recipe in item["recipes"])
        assert "strategies/authoring/recipes/common_failures.md" in item["recipes"]

    one = capability_payload("market_rank")
    assert one["id"] == "market_rank"
    assert one["registry_version"] == payload["registry_version"]
    assert "index_timing_columns" in capability_payload("index_timing")["meta_keys"]
    assert "board_timing_columns" in capability_payload("board_timing")["meta_keys"]
    panel_prerequisites = " ".join(capability_payload("panel_signals")["prerequisites"])
    assert "panel.use_signal_hook=true" in panel_prerequisites
    assert "use_panel_signal_hook=1" in panel_prerequisites
    assert "full price-panel source" in panel_prerequisites
    for capability_id in ("point_in_time_data", "reference_series"):
        advanced_data = capability_payload(capability_id)
        assert advanced_data["requires_full_panel"] is True
        assert advanced_data["accepted_panel_sources"] == [
            "auto",
            "parquet",
            "summary_table",
        ]
    breadth = capability_payload("market_breadth")
    assert breadth["author_hooks"] == ["market_feature_sources"]
    assert "build_market_features" in breadth["framework_surfaces"]
    assert "mean, sum, median, count, min, max, or std" in " ".join(breadth["prerequisites"])
    assert "exclude NaN" in " ".join(breadth["prerequisites"])
    research = capability_payload("research_contract")
    assert {"sort_spec", "portfolio_num_j", "portfolio_num_i"} <= set(research["meta_keys"])
    assert "STRATEGY_SEMANTICS" in " ".join(research["prerequisites"])
    assert capability_payload("nav_risk")["recipe"].endswith("risk_controls.md")
    assert "normal, warning, danger, clear" in " ".join(
        capability_payload("nav_risk")["prerequisites"]
    )
    assert "normal, warning, danger, lock" in " ".join(
        capability_payload("drawdown_risk")["prerequisites"]
    )


@pytest.mark.parametrize(
    ("advanced", "capability", "stage"),
    [
        (
            AdvancedStrategySpec(
                auxiliary_data=(
                    AuxiliaryDataSpec(dataset="fundamentals", fields=("roe",)),
                ),
            ),
            "point_in_time_data",
            "point_in_time_data",
        ),
        (
            AdvancedStrategySpec(
                reference_series=(
                    ReferenceSeriesSpec(name="benchmark", symbol="000300.SH"),
                ),
            ),
            "reference_series",
            "reference_series_injection",
        ),
    ],
)
def test_declared_data_inputs_require_full_panel(
    advanced: AdvancedStrategySpec,
    capability: str,
    stage: str,
) -> None:
    requirements = resolve_strategy_requirements(
        spec=SimpleNamespace(),
        strategy=SimpleNamespace(),
        meta={},
        advanced_spec=advanced,
    )

    assert requirements.requires_full_panel is True
    assert requirements.accepted_panel_sources == ("auto", "parquet", "summary_table")
    assert capability in requirements.capabilities
    assert stage in requirements.execution_stages


def test_capability_resolution_applies_defaults_dependencies_and_preconditions() -> None:
    assert resolve_capabilities("rule") == ("time_series_rules",)
    assert resolve_capabilities("panel") == (
        "panel_features",
        "panel_signals",
        "time_series_rules",
    )
    assert resolve_capabilities("panel", excluded=("panel_signals",)) == (
        "panel_features",
        "time_series_rules",
    )
    assert resolve_capabilities("panel", excluded=("panel_features",)) == (
        "panel_signals",
        "time_series_rules",
    )
    assert capability_payload("panel_signals")["depends_on"] == []
    assert resolve_capabilities(
        "panel",
        ("cross_section_transforms",),
        excluded=("panel_features",),
    ) == (
        "cross_section_transforms",
        "panel_signals",
        "time_series_rules",
    )
    assert resolve_capabilities("factor", "market_rank,nav_risk") == (
        "market_rank",
        "nav_risk",
        "time_series_rules",
    )

    with pytest.raises(ValueError, match="requires at least one"):
        resolve_capabilities("rule", ("market_passthrough",))
    with pytest.raises(ValueError, match="not available"):
        resolve_capabilities("rule", ("panel_features",))
    with pytest.raises(ValueError, match="Unknown strategy capabilities"):
        resolve_capabilities("rule", ("does_not_exist",))
    with pytest.raises(ValueError, match="requires panel_features or panel_signals"):
        resolve_capabilities(
            "panel",
            excluded=("panel_features", "panel_signals"),
        )
    with pytest.raises(ValueError, match="required authoring capabilities"):
        resolve_capabilities("rule", excluded=("time_series_rules",))
    with pytest.raises(ValueError, match="requires excluded dependency"):
        resolve_capabilities(
            "panel",
            ("cross_section_transforms",),
            excluded=("panel_signals",),
        )


def test_scaffold_validates_name_path_and_refuses_implicit_overwrite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result, path, generated = _scaffold(tmp_path, monkeypatch, "neutral_rule")

    assert result["status"] == "created"
    assert result["created"] is True
    assert path == generated.resolve() / "neutral_rule.py"
    assert path.is_file()

    with pytest.raises(FileExistsError):
        scaffold_strategy("neutral_rule")
    with pytest.raises(ValueError, match="lowercase Python module identifier"):
        scaffold_strategy("../Unsafe")
    with pytest.raises(ValueError, match="stay inside"):
        scaffold_strategy("neutral_rule", output_path=tmp_path / "neutral_rule.py", force=True)
    with pytest.raises(ValueError, match="filename must match"):
        scaffold_strategy("neutral_rule", output_path="different.py", force=True)

    overwritten = scaffold_strategy("neutral_rule", force=True)
    assert overwritten["status"] == "overwritten"
    assert overwritten["overwritten"] is True


@pytest.mark.parametrize(
    ("profile", "profile_token"),
    [
        ("rule", "def feature_engine("),
        ("factor", "def factor_engine("),
        ("panel", "def build_panel_features("),
    ],
)
def test_scaffold_profiles_are_neutral_and_use_fixed_runtime(
    profile: str,
    profile_token: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result, path, _ = _scaffold(tmp_path, monkeypatch, f"neutral_{profile}", profile=profile)
    source = path.read_text(encoding="utf-8")
    meta = _literal_assignment(source, "STRATEGY_META")

    ast.parse(source)
    assert profile_token in source
    assert "from strategies.api import create_template_runtime" in source
    assert "_RUNTIME = create_template_runtime(" in source
    assert "Strategy = _RUNTIME.create_strategy_class(" in source
    assert "__REQUIRED__" in source
    assert "NotImplementedError" in source
    assert ".astype(bool)" not in source
    assert "pd.Series(buy_cond, index=out.index)" not in source
    assert "pd.Series(sell_cond, index=out.index)" not in source
    assert meta["name"] == f"neutral_{profile}"
    assert meta["hypothesis"] == ""
    assert meta["portfolio_num_j"] == 1
    assert meta["portfolio_num_i"] == 1
    assert _literal_assignment(source, "STRATEGY_LIMITS") == {}
    assert result["manifest"]["profile"] == profile
    assert json.loads(json.dumps(result))["manifest"]["sha256"]

    lowered = source.casefold()
    for forbidden in ("momentum", "ma5", "ma10", "ma20", "annual_return", "win_rate"):
        assert forbidden not in lowered
    assert re.search(r"\b\d{4}-\d{2}-\d{2}\b", source) is None

    if profile == "panel":
        assert "from strategies.api import finalize_signals" in source
        assert "return finalize_signals(out, buy_cond, sell_cond)" in source
        assert "build_panel_features=build_panel_features" in source
        assert "build_panel_signals=build_panel_signals" in source
    else:
        assert "def build_panel_features(" not in source
        assert "finalize_signals" not in source


def test_research_contract_is_loaded_only_when_requested(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result, path, _ = _scaffold(
        tmp_path,
        monkeypatch,
        "research_ready_rule",
        capabilities=("research_contract",),
    )
    source = path.read_text(encoding="utf-8")
    meta = _literal_assignment(source, "STRATEGY_META")

    assert "research_contract" in result["manifest"]["capabilities"]
    assert meta["hypothesis"] == "__REQUIRED__"
    assert meta["validation"]["train_period"] == ["__REQUIRED__", "__REQUIRED__"]
    assert _literal_assignment(source, "STRATEGY_DESCRIPTION")["entry"] == "__REQUIRED__"
    assert "strategies/authoring/recipes/data_fields.md" in result["manifest"]["recipes"]


@pytest.mark.parametrize(
    ("entry_implementation", "expected_error"),
    [
        (
            '''    return (
        pd.Series(["false"] * len(df), index=df.index),
        pd.Series(False, index=df.index, dtype=bool),
    )''',
            "boolean-compatible",
        ),
        (
            '''    return (
        pd.Series(False, index=pd.RangeIndex(1, len(df) + 1), dtype=bool),
        pd.Series(False, index=df.index, dtype=bool),
    )''',
            "index must exactly match",
        ),
    ],
)
def test_scaffold_defers_signal_validation_to_public_guardrail(
    entry_implementation: str,
    expected_error: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, path, _ = _scaffold(tmp_path, monkeypatch, "strict_signal_rule")
    source = path.read_text(encoding="utf-8")
    source = source.replace(
        '''    # <editable id="feature_engine">
    raise NotImplementedError("__REQUIRED__: implement causal per-stock features")
    # </editable>''',
        "    return df.copy()",
    )
    source = source.replace(
        '''    # <editable id="entry_exit_rules">
    raise NotImplementedError("__REQUIRED__: implement aligned entry and exit conditions")
    # </editable>''',
        entry_implementation,
    )
    source = source.replace(
        '''    # <editable id="priority_score">
    raise NotImplementedError("__REQUIRED__: implement a finite candidate-priority value")
    # </editable>''',
        "    return pd.Series(1.0, index=df.index)",
    )
    namespace: dict[str, object] = {}
    exec(compile(source, str(path), "exec"), namespace)
    frame = pd.DataFrame(
        {
            "trade_date": ["2024-01-02", "2024-01-03"],
            "stock_code": ["000001.SZ", "000001.SZ"],
            "open": [10.0, 10.1],
            "high": [10.2, 10.3],
            "low": [9.9, 10.0],
            "close": [10.1, 10.2],
            "volume": [1000.0, 1100.0],
        }
    )

    trade_function = namespace["trade_function"]
    assert callable(trade_function)
    with pytest.raises(ValueError, match=expected_error):
        trade_function(frame)


def test_selected_capabilities_render_matching_switches_specs_and_hooks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requested = (
        "extra_price_columns",
        "market_rank",
        "market_breadth",
        "market_passthrough",
        "index_timing",
        "board_membership",
        "board_timing",
        "nav_risk",
        "drawdown_risk",
    )
    result, path, _ = _scaffold(
        tmp_path,
        monkeypatch,
        "all_rule_capabilities",
        capabilities=requested,
    )
    source = path.read_text(encoding="utf-8")
    meta = _literal_assignment(source, "STRATEGY_META")

    assert meta["use_market_features"] is True
    assert len(meta["market_rank_specs"]) == 1
    assert len(meta["market_aggregate_specs"]) == 1
    assert meta["market_feature_passthrough_cols"] == ["__REQUIRED__"]
    assert meta["use_index_timing"] is True
    assert meta["index_timing_columns"] == [
        "trade_date",
        "close",
        "volume",
        "amount",
        "high",
        "low",
        "open",
    ]
    assert meta["use_board_timing"] is True
    assert meta["require_board_member"] is True
    assert meta["board_index_codes"] == ["__REQUIRED__"]
    assert meta["board_timing_columns"] == [
        "trade_date",
        "close",
        "volume",
        "open",
        "high",
        "low",
    ]
    assert meta["risk_control"]["enable_nv"] is True
    assert meta["risk_control"]["enable_dd"] is True
    assert meta["price_columns"] == ["__REQUIRED__"]
    assert "def market_feature_sources(" in source
    assert "out = feature_engine(df)" in source
    assert "def build_index_timing_signal(" in source
    assert "def build_board_timing_signal(" in source
    assert set(requested) <= set(result["manifest"]["capabilities"])
    assert "strategies/authoring/recipes/common_failures.md" in result["manifest"]["recipes"]


@pytest.mark.parametrize(
    ("excluded", "present_hook", "absent_hook", "present_capability", "absent_capability"),
    [
        (
            "panel_signals",
            "def build_panel_features(",
            "def build_panel_signals(",
            "panel_features",
            "panel_signals",
        ),
        (
            "panel_features",
            "def build_panel_signals(",
            "def build_panel_features(",
            "panel_signals",
            "panel_features",
        ),
    ],
)
def test_panel_scaffold_can_select_one_independent_panel_hook(
    excluded: str,
    present_hook: str,
    absent_hook: str,
    present_capability: str,
    absent_capability: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result, path, _ = _scaffold(
        tmp_path,
        monkeypatch,
        f"panel_without_{excluded}",
        profile="panel",
        excluded_capabilities=(excluded,),
    )
    source = path.read_text(encoding="utf-8")

    ast.parse(source)
    assert present_hook in source
    assert absent_hook not in source
    assert present_capability in result["manifest"]["capabilities"]
    assert absent_capability not in result["manifest"]["capabilities"]
    assert result["manifest"]["excluded_capabilities"] == [excluded]
    if excluded == "panel_signals":
        assert "finalize_signals" not in source
        assert "build_panel_signals=build_panel_signals" not in source
    else:
        assert "from strategies.api import finalize_signals" in source
        assert "build_panel_features=build_panel_features" not in source


def test_advanced_scaffold_is_public_api_only_and_loads_as_descriptor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requested = (
        "cross_section_transforms",
        "point_in_time_data",
        "position_policy",
        "reference_series",
        "target_weight_decision",
        "typed_parameters",
    )
    result, path, _ = _scaffold(
        tmp_path,
        monkeypatch,
        "advanced_panel_contract",
        profile="panel",
        capabilities=requested,
    )
    source = path.read_text(encoding="utf-8")
    ast.parse(source)
    meta = _literal_assignment(source, "STRATEGY_META")

    assert "from strategies.api import create_template_runtime" in source
    assert "from strategies.api import finalize_signals, resolve_declared_parameters" in source
    assert "PARAMETERS = resolve_declared_parameters(STRATEGY_META)" in source
    assert "def build_target_weights(context):" in source
    assert "build_target_weights=build_target_weights" in source
    assert "build_panel_signals=build_panel_signals" in source
    assert "strategies.factory" not in source
    assert "strategies.templates.runtime" not in source
    assert "strategies.base" not in source
    assert "fallback" not in source.casefold()
    assert meta["strategy_parameter_specs"]["lookback"]["type"] == "int"
    assert meta["portfolio_construction"]["mode"] == "fixed_weight"
    assert {
        "cross_section_transforms",
        "panel_signals",
        "portfolio_construction",
        *requested,
    } <= set(result["manifest"]["capabilities"])

    meta["hypothesis"] = "Advanced contract parsing fixture."
    meta["auxiliary_data_specs"] = [
        {
            "dataset": "fundamentals",
            "fields": ["roe"],
            "key_columns": ["stock_code"],
            "available_at_column": "available_at",
            "available_at_output_col": "fundamentals_available_at",
            "join_policy": "asof_backward",
            "required": True,
        }
    ]
    meta["reference_series_specs"] = [
        {
            "name": "benchmark",
            "symbol": "000300.SH",
            "fields": ["close"],
            "output_prefix": "benchmark_",
            "join_policy": "asof_backward",
        }
    ]
    meta["cross_section_transform_specs"] = [
        {
            "source_col": "candidate_priority",
            "output_col": "candidate_rank",
            "method": "pct_rank",
            "ascending": False,
        }
    ]
    meta["position_policy"] = {
        "min_hold_days": 1,
        "max_hold_days": 20,
        "stop_loss_return": -0.10,
        "take_profit_return": 0.20,
        "trailing_drawdown": -0.08,
        "cooldown_after_exit_days": 2,
    }
    meta["strategy_parameter_specs"]["lookback"]["description"] = "Rolling lookback"
    completed = _replace_literal_assignment(source, "STRATEGY_META", meta)
    path.write_text(completed, encoding="utf-8")
    monkeypatch.setenv("ALLOW_UNSAFE_STRATEGY_PATH", "1")

    descriptor = load_strategy_descriptor(str(path))

    assert descriptor.parameters == {"lookback": 20}
    assert descriptor.advanced.auxiliary_data[0].dataset == "fundamentals"
    assert descriptor.advanced.reference_series[0].symbol == "000300.SH"
    assert descriptor.advanced.cross_section_transforms[0].output_col == "candidate_rank"
    assert descriptor.advanced.position_policy.max_hold_days == 20
    assert descriptor.advanced.portfolio_construction.mode == "fixed_weight"
    assert "build_target_weights" in descriptor.hooks


def test_market_features_stay_disabled_without_rank_or_breadth(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, path, _ = _scaffold(tmp_path, monkeypatch, "plain_factor", profile="factor")
    source = path.read_text(encoding="utf-8")
    meta = _literal_assignment(source, "STRATEGY_META")

    assert meta["use_market_features"] is False
    assert meta["market_rank_specs"] == []
    assert meta["market_aggregate_specs"] == []
    assert meta["market_feature_passthrough_cols"] == []
    assert "def market_feature_sources(" not in source


def test_completed_minimal_rule_scaffold_passes_strict_authoring(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from strategies.static_check import check_strategy_source

    _, path, _ = _scaffold(tmp_path, monkeypatch, "completed_rule")
    source = path.read_text(encoding="utf-8")
    source = source.replace(
        '''    # <editable id="feature_engine">
    raise NotImplementedError("__REQUIRED__: implement causal per-stock features")
    # </editable>''',
        '''    out = df.copy()
    out["feature_value"] = pd.to_numeric(out["close"], errors="coerce")
    return out''',
    )
    source = source.replace(
        '''    # <editable id="entry_exit_rules">
    raise NotImplementedError("__REQUIRED__: implement aligned entry and exit conditions")
    # </editable>''',
        '''    buy_cond = df["feature_value"].notna()
    sell_cond = pd.Series(False, index=df.index, dtype=bool)
    return buy_cond, sell_cond''',
    )
    source = source.replace(
        '''    # <editable id="priority_score">
    raise NotImplementedError("__REQUIRED__: implement a finite candidate-priority value")
    # </editable>''',
        '''    return df["feature_value"].fillna(float("-inf"))''',
    )
    meta = _literal_assignment(source, "STRATEGY_META")
    meta.update(
        {
            "hypothesis": "A causal close-level feature can rank eligible candidates.",
            "universe_assumption": {
                "source": "runtime",
                "locked": False,
                "notes": "Uses the runtime universe without a point-in-time membership claim.",
            },
            "validation": {
                "train_period": ["2020-01-01", "2023-12-31"],
                "test_period": ["2024-01-01", "2025-12-31"],
            },
            "expected_market_regimes": ["mixed"],
            "portfolio_num_j": 2,
            "portfolio_num_i": 2,
        }
    )
    source = _replace_literal_assignment(source, "STRATEGY_META", meta)
    source = _replace_literal_assignment(
        source,
        "STRATEGY_SEMANTICS",
        {
            "strategy_type": "rule",
            "holding_period": "one or more trading days",
            "market": "A_share",
            "timeframe": "daily",
            "primary_signals": ["causal close-level availability"],
            "risk_profile": "engine-owned risk controls",
        },
    )
    source = _replace_literal_assignment(
        source,
        "STRATEGY_DESCRIPTION",
        {
            "entry": "Enter eligible rows with an available causal feature.",
            "exit": "No strategy-owned exit in this minimal contract fixture.",
            "ranking": "Rank by the finite causal close-level feature.",
            "market_features": "No cross-sectional market feature injection.",
            "risk": "Execution and portfolio risk remain engine owned.",
            "data_assumptions": "Requires the declared daily OHLCV fields.",
        },
    )

    assert "__REQUIRED__" not in source
    assert "NotImplementedError" not in source
    report = check_strategy_source(
        source,
        path="completed_rule.py",
        strict_authoring=True,
    )
    assert report["ok"] is True, report["issues"]
    assert not any(
        issue["code"] == "sort_spec_column_not_statically_produced"
        for issue in report["issues"]
    )
