from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


pytestmark = pytest.mark.unit


TEMPLATE_PATH = ROOT / "strategies" / "templates" / "template.py"
THREE_STAGE_TEMPLATE_PATH = ROOT / "strategies" / "templates" / "template_3stage.py"
BASELINE_TEMPLATE_PATH = ROOT / "strategies" / "templates" / "template_current_baseline.py"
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
        "Do not write direction/buy_signal_raw/sell_signal_raw/buy_signal/sell_signal",
        "Do not implement a portfolio state machine",
        "no shift(-1)",
    ):
        assert token in text


def test_contract_and_legacy_templates_are_available_for_ab_testing() -> None:
    contract = _text(CONTRACT_PATH)
    legacy = _text(THREE_STAGE_TEMPLATE_PATH)
    baseline = _text(BASELINE_TEMPLATE_PATH)
    original_full = _text(ORIGINAL_FULL_TEMPLATE_PATH)

    assert "默认模板是 `template.py`，采用 rule-first hook" in contract
    assert "feature_engine -> entry_exit_rules -> priority_score" in contract
    assert "旧 `factor_engine -> ranking -> signal` 命名只属于 `template_3stage.py`" in contract
    assert "`template_original_full.py` 是从该快照恢复出的原版完整模板副本" in contract
    assert "Legacy three-stage AI strategy template" in legacy
    assert "AI_EDITABLE_LAYOUT: factor_engine, ranking, signal" in legacy
    assert "AI_STRATEGY_CONTRACT" in baseline
    assert "AI_HOOK: _add_shared_indicators" in baseline
    assert "AI_STRATEGY_CONTRACT" in original_full
    assert "AI_HOOK: _add_shared_indicators" in original_full
    assert original_full == baseline


def test_template_readme_matches_rule_first_default() -> None:
    readme = _text(README_PATH)

    for token in (
        "默认生成入口是 `template.py`",
        "rule-first",
        "feature_engine/market_feature_sources/entry_exit_rules/priority_score",
        "旧三段式对比模板",
        "不推荐作为新策略默认起点",
        "score` 只表示同一天候选之间的 TopN 优先级",
        "market_rank_specs",
        "market_aggregate_specs",
        "buy_cond=True",
        "contract_check.json",
        "template_current_baseline.py",
        "template_original_full.py",
        "template_3stage.py",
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
