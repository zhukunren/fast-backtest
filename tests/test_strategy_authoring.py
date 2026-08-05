from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from backtest.market_rank import (
    attach_market_rank_columns_to_panel,
    build_market_rank_store_from_feature_panel,
)
from strategies.authoring import (
    capability_payload,
    check_strategy_path,
    list_capabilities,
    resolve_capabilities,
    scaffold_strategy,
)
from strategies.authoring import scaffold as scaffold_module
from strategies.spec import get_strategy_spec


pytestmark = pytest.mark.unit


def _scaffold(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    **kwargs,
) -> tuple[dict[str, object], Path]:
    generated = tmp_path / "strategy_library" / "generated"
    monkeypatch.setattr(scaffold_module, "GENERATED_STRATEGY_DIR", generated)
    result = scaffold_strategy(name, **kwargs)
    return result, Path(result["path"])


def test_authoring_security_remains_blocking_when_ast_diagnostics_are_skipped(
    tmp_path: Path,
) -> None:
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
    assert "build_panel_features" in combined
    assert "build_panel_signals" in combined
    assert "build_market_features" not in combined
    assert "panel.use_signal_hook" not in combined
    assert "stock_feature_engine" not in combined

    runtime_payload = capability_payload(runtime_id="v1")
    records = {item["id"]: item for item in runtime_payload["capabilities"]}
    assert records["cross_section_transforms"]["runtime"]["status"] == "available"
    assert records["portfolio_construction"]["runtime"]["status"] == "unavailable"
    assert records["portfolio_construction"]["runtime"]["missing_capabilities"] == [
        "portfolio_construction"
    ]


def test_capability_resolution_keeps_panel_execution_explicit() -> None:
    resolved = resolve_capabilities("panel", ["market_rank"])

    assert {"market_rank", "panel_features", "panel_signals"} <= set(resolved)
    market_rank = capability_payload("market_rank")
    assert market_rank["requires_full_panel"] is True
    assert market_rank["accepted_panel_sources"] == ["auto", "parquet", "summary_table"]

    with pytest.raises(ValueError, match="Cannot exclude required authoring capabilities"):
        resolve_capabilities("panel", excluded=["panel_signals"])


def test_rule_profile_can_request_market_rank_without_switching_authoring_profile() -> None:
    resolved = resolve_capabilities("rule", ["market_rank"])

    assert {"market_rank", "time_series_rules"} <= set(resolved)
    assert "panel_features" not in resolved
    assert "panel_signals" not in resolved


@pytest.mark.parametrize("profile", ["rule", "factor", "panel"])
def test_scaffold_profiles_emit_their_declared_authoring_path(
    profile: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result, path = _scaffold(
        tmp_path,
        monkeypatch,
        f"candidate_{profile}",
        profile=profile,
    )
    source = path.read_text(encoding="utf-8")

    assert result["manifest"]["profile"] == profile
    assert "'execution_mode': 'panel'" in source
    assert "def build_panel_features(" in source
    assert "def build_panel_signals(" in source
    assert "trade_function" not in source
    assert "build_market_features" not in source
    if profile == "panel":
        assert "_RUNTIME" not in source
        assert "market_feature_sources" not in source
        assert "stock_feature_engine" not in source
        assert "Strategy = create_strategy_class(" in source
        assert "build_panel_feature_sources=" not in source
    else:
        assert "_RUNTIME = create_template_runtime(" in source
        assert "build_panel_feature_sources=" in source
        assert "Strategy = _RUNTIME.create_strategy_class(" in source
    compile(source, str(path), "exec")


def test_scaffold_blocks_runtime_unavailable_capability_without_explicit_opt_in(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    generated = tmp_path / "strategy_library" / "generated"
    monkeypatch.setattr(scaffold_module, "GENERATED_STRATEGY_DIR", generated)

    with pytest.raises(ValueError, match="cannot execute selected capabilities"):
        scaffold_strategy(
            "candidate_portfolio_schema",
            profile="rule",
            capabilities=["portfolio_construction"],
        )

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


def test_scaffold_normalizes_the_standard_runtime_identifier(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result, _path = _scaffold(
        tmp_path,
        monkeypatch,
        "candidate_normalized_runtime",
        runtime_id=" V1 ",
    )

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
    meta["market_rank_specs"] = [
        {
            "feature_col": "alpha",
            "rank_col": "alpha_rank",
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


def _rank_completed_features(
    namespace: dict[str, object],
    features: pd.DataFrame,
) -> pd.DataFrame:
    meta = namespace["STRATEGY_META"]
    spec = get_strategy_spec(module=SimpleNamespace(STRATEGY_META=meta))
    store = build_market_rank_store_from_feature_panel(
        feature_panel=features,
        stock_code_list=["000001.SZ", "000002.SZ"],
        spec=spec,
    )
    assert store is not None
    return attach_market_rank_columns_to_panel(features, rank_store=store)


def test_panel_market_rank_scaffold_executes_direct_full_panel_sequence() -> None:
    capabilities = resolve_capabilities("panel", ["market_rank"])
    source = scaffold_module._render_strategy("candidate_panel_rank", "panel", capabilities)
    source = source.replace(
        '''    raise NotImplementedError(
        "__REQUIRED__: add causal panel features without changing keys, rows, order, or prices"
    )''',
        '''    out["alpha"] = pd.to_numeric(out["close"], errors="coerce")''',
    ).replace(
        '''    raise NotImplementedError(
        "__REQUIRED__: define aligned buy_cond, sell_cond, and candidate_priority"
    )''',
        '''    buy_cond = out["alpha_rank"].eq(1)
    sell_cond = pd.Series(False, index=out.index, dtype=bool)
    candidate_priority = -out["alpha_rank"]''',
    )
    namespace = _execute_scaffold(source, module_name="candidate_panel_rank")
    strategy = namespace["Strategy"]()
    panel = _market_rank_panel().sample(frac=1.0, random_state=20260805).reset_index(drop=True)
    expected_keys = panel.loc[:, ["trade_date", "stock_code"]]

    features = strategy.build_panel_features(panel)
    ranked = _rank_completed_features(namespace, features)
    signals = strategy.build_panel_signals(ranked)

    pd.testing.assert_frame_equal(
        features.loc[:, ["trade_date", "stock_code"]],
        expected_keys,
    )
    pd.testing.assert_frame_equal(
        signals.loc[:, ["trade_date", "stock_code"]],
        expected_keys,
    )
    assert "alpha" in features.columns
    assert set(ranked["alpha_rank"]) == {1, 2}
    assert signals.loc[signals["alpha_rank"].eq(1), "buy_signal_raw"].all()
    assert not signals.loc[signals["alpha_rank"].eq(2), "buy_signal_raw"].any()


@pytest.mark.parametrize("profile", ["rule", "factor"])
def test_adapter_profiles_execute_per_stock_market_sources_before_rank(
    profile: str,
) -> None:
    capabilities = resolve_capabilities(profile, ["market_rank"])
    source = scaffold_module._render_strategy(f"candidate_{profile}_rank", profile, capabilities)
    source = source.replace(
        '    raise NotImplementedError("__REQUIRED__: implement causal per-stock features")',
        '''    out = df.copy()
    out["alpha"] = pd.to_numeric(out["close"], errors="coerce")
    return out''',
    ).replace(
        '    raise NotImplementedError("__REQUIRED__: implement a causal factor_value column")',
        '''    out = df.copy()
    out["factor_value"] = pd.to_numeric(out["close"], errors="coerce")
    out["alpha"] = out["factor_value"]
    return out''',
    ).replace(
        '''    raise NotImplementedError(
        "__REQUIRED__: produce every declared rank, aggregate, and passthrough source column"
    )''',
        "    return df.copy()",
    )
    namespace = _execute_scaffold(source, module_name=f"candidate_{profile}_rank")
    strategy = namespace["Strategy"]()

    features = strategy.build_panel_features(_market_rank_panel())
    ranked = _rank_completed_features(namespace, features)

    assert "market_feature_sources" in source
    assert "build_panel_feature_sources=" in source
    assert features.groupby("stock_code", sort=False)["alpha"].count().to_dict() == {
        "000001.SZ": 2,
        "000002.SZ": 2,
    }
    assert set(ranked["alpha_rank"]) == {1, 2}


def test_scaffold_refuses_implicit_overwrite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _result, path = _scaffold(tmp_path, monkeypatch, "candidate_alpha")

    with pytest.raises(FileExistsError):
        scaffold_strategy("candidate_alpha")

    assert path.is_file()
