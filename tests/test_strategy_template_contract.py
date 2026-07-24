from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


pytestmark = pytest.mark.unit


TEMPLATE_PATH = ROOT / "strategies" / "templates" / "template.py"
ORIGINAL_FULL_TEMPLATE_PATH = ROOT / "strategies" / "templates" / "template_original_full.py"
CONTRACT_PATH = ROOT / "strategies" / "templates" / "AI_STRATEGY_CONTRACT.md"
README_PATH = ROOT / "strategies" / "templates" / "README.md"

RULE_FIRST_EDITABLES = [
    "feature_engine",
    "market_feature_sources",
    "entry_exit_rules",
    "priority_score",
    "index_timing",
    "board_timing",
]


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _editable_ids(source: str) -> list[str]:
    return re.findall(r"<editable\s+id=[\"']([^\"']+)[\"']", source)


def test_default_template_is_rule_first_runtime_template() -> None:
    text = _text(TEMPLATE_PATH)

    for token in (
        "AI_STRATEGY_CONTRACT",
        "Rule-first AI strategy template",
        "AI_EDITABLE_LAYOUT: feature_engine, market_feature_sources, entry_exit_rules, priority_score, index_timing, board_timing",
        "CAPABILITY_MAP",
        "Single-stock time-series rules",
        "Cross-sectional ranks",
        "Market breadth / daily aggregates",
        "Candidate priority",
        "SWITCH_GUIDE",
        "use_market_features=True",
        "market_rank_specs",
        "market_aggregate_specs",
        "use_index_timing",
        "use_board_timing / require_board_member",
        "feature_engine -> entry_exit_rules -> priority_score",
        "buy_cond=True means",
        "score only ranks same-day",
        "create_template_runtime",
        "AI_LOCKED_BLOCK",
        "Strategy = _RUNTIME.create_strategy_class",
    ):
        assert token in text

    assert "factor_engine -> ranking -> signal" not in text
    assert "signal_strength" not in text


def test_default_template_makes_capability_freedom_explicit() -> None:
    text = _text(TEMPLATE_PATH)

    for token in (
        "CAPABILITY_FREEDOM",
        "replaceable example scaffolding",
        "TOOL_MAP is not exhaustive",
        "helper functions or classes",
        "project APIs or installed libraries",
        "custom indicators, statistics, models",
        "not the capability ceiling",
        "Do not launch CLIs or subprocesses",
        "not runtime limits",
        "do not need to be derived from score",
        "does not need to be normalized",
    ):
        assert token in text


def test_default_template_exposes_rule_first_editables_in_order() -> None:
    text = _text(TEMPLATE_PATH)

    assert _editable_ids(text) == RULE_FIRST_EDITABLES
    for task in RULE_FIRST_EDITABLES:
        assert f"AI_EDIT_TASK: {task}" in text


def test_default_template_declares_research_contract_defaults() -> None:
    text = _text(TEMPLATE_PATH)

    for token in (
        '"name":',
        '"hypothesis":',
        '"required_fields":',
        '"universe_assumption":',
        '"validation":',
        '"train_period":',
        '"test_period":',
        '"expected_market_regimes":',
        '"source": "runtime"',
        '"locked": False',
    ):
        assert token in text
    assert '"top_n":' not in text


def test_default_template_keeps_advanced_features_visible_but_disabled() -> None:
    text = _text(TEMPLATE_PATH)

    for token in (
        '"use_market_features": False',
        '"market_rank_specs": []',
        '"market_aggregate_specs": []',
        '"market_feature_passthrough_cols": []',
        '"use_index_timing": False',
        '"use_board_timing": False',
        '"require_board_member": False',
        '"board_index_codes": []',
        "mf_rank_score",
        "mf_is_up",
        "market_pos_ratio",
        "market_feature_sources",
        "framework-generated market features",
        "Do not do cross-sectional rank/aggregate inside a single-stock df",
        "The framework builds the full market panel",
        "single-stock groupby(\"trade_date\") cross-sectional calculations",
    ):
        assert token in text


def test_default_template_preserves_rule_signal_semantics() -> None:
    text = _text(TEMPLATE_PATH)

    for token in (
        "entry_exit_rules",
        "directly generate a first-class rule output",
        "buy_cond/sell_cond",
        "priority_score",
        "score ranks",
        "it is not a signal state or weight",
        "df.loc[~candidate_mask, \"score\"] = -1e9",
        "Do not write direction/buy_signal_raw/sell_signal_raw/buy_signal/sell_signal/next_up_limit_ok",
        "Do not implement a portfolio state machine",
        "no shift(-1)",
    ):
        assert token in text


def test_contract_and_legacy_module_name_use_canonical_template() -> None:
    contract = _text(CONTRACT_PATH)
    original_full = _text(ORIGINAL_FULL_TEMPLATE_PATH)

    assert "默认模板是 `template.py`，采用 rule-first hook" in contract
    assert "feature_engine -> entry_exit_rules -> priority_score" in contract
    assert "`template_original_full.py` 仅保留历史模块名并复用默认模板" in contract
    assert "strategies.templates.template import *" in original_full
    assert len(original_full.splitlines()) < 10


def test_template_readme_matches_rule_first_default() -> None:
    readme = _text(README_PATH)

    for token in (
        "默认生成入口是 `template.py`",
        "rule-first",
        "feature_engine/market_feature_sources/entry_exit_rules/priority_score",
        "score` 只表示同一天候选之间的 TopN 优先级",
        "market_rank_specs",
        "market_aggregate_specs",
        "buy_cond=True",
        "contract_check.json",
        "template_original_full.py",
        "AI_STRATEGY_CONTRACT.md",
        "--expected-editables feature_engine,market_feature_sources,entry_exit_rules,priority_score,index_timing,board_timing",
    ):
        assert token in readme

    assert "唯一权威入口" not in readme
    assert "thin_template.py" not in readme


def test_removed_market_rank_fields_do_not_reappear() -> None:
    combined = "\n".join(
        [
            _text(TEMPLATE_PATH),
            _text(README_PATH),
            _text(CONTRACT_PATH),
        ]
    )

    for removed in (
        "market_feature_source_col",
        "market_rank_ascending",
        "use_market_rank",
        "market_rank_feature_col",
        "market_rank_passthrough_cols",
    ):
        assert removed not in combined


def test_template_docs_expose_canonical_parallel_and_expert_surfaces() -> None:
    combined = "\n".join((_text(TEMPLATE_PATH), _text(README_PATH), _text(CONTRACT_PATH)))

    for token in (
        "tools/codex_strategy.py",
        "tools/codex_campaign.py",
        "--n-jobs auto",
        "build_panel_features",
        "build_panel_signals",
        "benchmark_panel_fastpath.py",
        "inspect_run_artifacts.py",
    ):
        assert token in combined
    assert "python tools/agent_strategy_backtest.py" not in combined


def test_factor_template_is_prefix_causal_and_keeps_warmup_out_of_candidates() -> None:
    from core.strategy_spec import get_strategy_spec, validate_strategy_contract
    from strategies.templates import factor_template

    row_count = 140
    frame = pd.DataFrame(
        {
            "trade_date": pd.date_range("2024-01-01", periods=row_count),
            "stock_code": ["000001.SZ"] * row_count,
            "close": np.linspace(10.0, 18.0, row_count) + np.sin(np.arange(row_count) / 5.0),
        }
    )
    prefix_rows = 110
    prefix = factor_template._add_factor_features(frame.iloc[:prefix_rows].copy())
    full_prefix = factor_template._add_factor_features(frame.copy()).iloc[:prefix_rows]

    pd.testing.assert_series_equal(
        prefix["factor_value"],
        full_prefix["factor_value"],
        check_names=False,
    )
    buy_cond, _, _ = factor_template.build_strategy_signals(frame.iloc[:20].copy())
    assert not buy_cond.any()

    for key in (
        "name",
        "hypothesis",
        "required_fields",
        "universe_assumption",
        "validation",
        "expected_market_regimes",
    ):
        assert key in factor_template.STRATEGY_META

    contract = validate_strategy_contract(get_strategy_spec(module=factor_template), strict=True)
    assert contract["ok"] is True
    assert contract["status"] == "pass"
    assert contract["issues"] == []


def test_template_runtime_exposes_optional_panel_hooks() -> None:
    from strategies.templates.runtime import create_template_runtime

    def _build_strategy_signals(df: pd.DataFrame):
        condition = pd.Series(False, index=df.index)
        df["score"] = 0.0
        return condition, condition, df

    def _market_features(df: pd.DataFrame) -> pd.DataFrame:
        return df.loc[:, ["trade_date", "stock_code"]].copy()

    def _timing(df: pd.DataFrame) -> pd.Series:
        return pd.Series(True, index=df.index)

    def _panel_features(panel: pd.DataFrame) -> pd.DataFrame:
        out = panel.copy()
        out["panel_feature"] = 1.0
        return out

    def _panel_signals(panel: pd.DataFrame) -> pd.DataFrame:
        out = panel.copy()
        out["panel_signal"] = True
        return out

    runtime = create_template_runtime(
        strategy_meta={"sort_spec": ["-score"]},
        build_strategy_signals=_build_strategy_signals,
        build_market_features_hook=_market_features,
        build_index_timing_signal=_timing,
        build_board_timing_signal=_timing,
    )
    strategy_class = runtime.create_strategy_class(
        build_panel_features=_panel_features,
        build_panel_signals=_panel_signals,
    )
    panel = pd.DataFrame({"trade_date": [pd.Timestamp("2025-01-02")], "stock_code": ["000001.SZ"]})

    strategy = strategy_class()
    assert strategy.build_panel_features(panel)["panel_feature"].tolist() == [1.0]
    assert strategy.build_panel_signals(panel)["panel_signal"].tolist() == [True]
