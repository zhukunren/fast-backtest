from __future__ import annotations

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
CONTRACT_PATH = ROOT / "strategies" / "templates" / "AI_STRATEGY_CONTRACT.md"


def _template_text() -> str:
    return TEMPLATE_PATH.read_text(encoding="utf-8")


def _three_stage_text() -> str:
    return THREE_STAGE_TEMPLATE_PATH.read_text(encoding="utf-8")


def test_template_preserves_ai_strategy_contract_sections() -> None:
    text = _template_text()

    for token in (
        "AI_STRATEGY_CONTRACT",
        "SCOPE",
        "AI_EXECUTION_MAP",
        "AI_RUNTIME_BOUNDARIES",
        "AI_HOOK: STRATEGY_SEMANTICS",
        "AI_HOOK: STRATEGY_DESCRIPTION",
        "AI_HOOK: STRATEGY_LIMITS",
        "AI_HOOK: STRATEGY_META",
        "AI_FEATURE_DECISION_RULES",
        "AI_SELF_CHECKLIST",
        "AI_HOOK: build_time_ok",
        "AI_HOOK: build_board_time_ok",
        "AI_HOOK: _add_shared_indicators",
        "AI_HOOK: build_market_features",
        "AI_HOOK: trade_function",
        "AI_LOCKED_BLOCK",
        "=== SIGNAL BLOCK BEGIN (DO NOT EDIT) ===",
        "=== SIGNAL BLOCK END ===",
        "Strategy = create_strategy_class",
    ):
        assert token in text


def test_template_preserves_expected_ai_edit_tasks() -> None:
    text = _template_text()

    for task in (
        "index_code",
        "timing_filter",
        "board_timing_filter",
        "shared_indicators",
        "market_features",
        "indicators",
        "topn_features",
        "timing",
        "conditions",
    ):
        assert f"AI_EDIT_TASK: {task}" in text
        assert f'id="{task}"' in text


def test_three_stage_template_exposes_only_core_strategy_editables() -> None:
    text = _three_stage_text()

    assert "AI_EDITABLE_LAYOUT: factor_engine, ranking, signal" in text
    for task in ("factor_engine", "ranking", "signal"):
        assert f"AI_EDIT_TASK: {task}" in text
        assert f'id="{task}"' in text

    forbidden_core_tasks = (
        "shared_indicators",
        "market_features",
        "indicators",
        "topn_features",
        "conditions",
        "timing",
    )
    for task in forbidden_core_tasks:
        assert f'id="{task}"' not in text

    assert "AI_STRATEGY_CONTRACT.md" in text
    assert "Strategy = _RUNTIME.create_strategy_class" in text


def test_contract_and_baseline_template_are_available_for_ab_testing() -> None:
    contract = CONTRACT_PATH.read_text(encoding="utf-8")
    baseline = BASELINE_TEMPLATE_PATH.read_text(encoding="utf-8")

    assert "AI Strategy Contract" in contract
    assert "factor_engine -> ranking -> signal" in contract
    assert "template_3stage.py" in contract
    assert "AI_STRATEGY_CONTRACT" in baseline
    assert "AI_HOOK: _add_shared_indicators" in baseline


def test_template_declares_market_feature_layer_semantics() -> None:
    text = _template_text()

    for token in (
        "市场特征预计算层",
        "Market Feature Layer",
        "market_rank_specs",
        "market_aggregate_specs",
        "market_feature_passthrough_cols",
        "market_pct_rank",
        "market_rank_count",
        "rank_col/pct_col/count_col",
        "市场宽度",
        "market_pos_ratio",
        "MARKET_RANK_SPECS_CHAIN",
        "MARKET_AGGREGATE_SPECS_CHAIN",
        "Sort Feature Layer",
        "最终排序分数",
        "market_rank/mf_rank/mom_rank",
        "最终 score 和交易条件仍在 trade_function 中组合",
        "AI_QUICK_DECISION_GUIDE",
        "use_market_features=True 表示启用 Market Feature Layer",
        "策略语义声明",
        "STRATEGY_SEMANTICS",
        "STRATEGY_DESCRIPTION",
        "STRATEGY_LIMITS",
        "strategy_semantics=STRATEGY_SEMANTICS",
        "strategy_description=STRATEGY_DESCRIPTION",
        "strategy_limits=STRATEGY_LIMITS",
        "本字典不驱动买卖",
        "只用于解释、比较、审计",
        "超预算只产生静态检查 warning",
        "strategy_type",
        "holding_period",
        "模板只约束函数输出格式和回测语义",
        "各函数只约束返回格式和生效语义",
        "模板不限制计算方法",
        "AI 可自由选择任何指标、因子、统计方法",
        "signal_strength/entry_gate 都可删除、替换或不用",
        "示例代码仅为示例，不是推荐上限或强制范式",
        "score 可以直接由规则、因子、模型输出或横截面特征生成",
        "不需要先生成 signal_strength",
        "signal_strength/entry_gate 只是默认示例",
        "entry_gate",
        "buy_threshold",
        "sell_threshold",
        "计算方法、指标、模型和中间列自由",
        "可自由生成辅助指标、门控",
        "常规路径下是单只股票的日线 df",
        "框架会对多只股票分别调用后拼接全市场结果",
        '不要在本函数里对单票 df 做 groupby("trade_date").rank()',
        "timing_ok 变量默认仅用于保持公共调用兼容",
        "本模板只用于生成 V1 日线 TopN 股票策略",
        "trade_function 只处理单只股票的日线序列",
        "buy_cond=True 只表示进入买入候选，不保证成交",
        "sort_spec 只影响同一天多个候选之间的优先级",
        "use_board_timing=True 且 require_board_member=False 时，board_index_codes 不能留空",
        "rolling(center=True)",
        "STRATEGY_DESCRIPTION 是否和实际条件、排序字段一致",
        "市场特征层输出建议使用 mf_ 前缀",
        "最终 TopN 排序 score 只在 trade_function 中生成",
        "mf_rank_score",
        "score 是最终 TopN 排序列",
        "buy_threshold/sell_threshold 默认只作用于 0~1 的 signal_strength",
        "use_market_features=False 时，禁止引用 market_rank",
    ):
        assert token in text


def test_template_defaults_keep_advanced_filters_disabled() -> None:
    text = _template_text()

    assert '"use_index_timing": False' in text
    assert '"use_board_timing": False' in text
    assert '"require_board_member": False' in text
    assert '"market_rank_specs": []' in text
    assert '"market_aggregate_specs": []' in text


def test_template_readme_declares_single_template_source_of_truth() -> None:
    readme = (ROOT / "strategies" / "templates" / "README.md").read_text(encoding="utf-8")

    assert "唯一权威入口" in readme
    assert "template.py" in readme
    assert "thin_template.py" not in readme
    assert "市场特征预计算层" in readme
    assert "signal_strength" in readme
    assert "entry_gate" in readme
    assert "模板只约束函数输出格式和回测语义" in readme
    assert "各函数只约束返回格式和生效语义" in readme
    assert "STRATEGY_SEMANTICS" in readme
    assert "STRATEGY_DESCRIPTION" in readme
    assert "STRATEGY_LIMITS" in readme
    assert "market_rank_specs" in readme
    assert "market_aggregate_specs" in readme
    assert "透传列" in readme
    assert "mf_pct_rank" in readme
    assert "运行时边界" in readme
    assert "功能选择" in readme
    assert "自检清单" in readme
    assert "minimal_momentum.py" in readme
    assert "mean_reversion_example.py" in readme
    assert "market_rank_example.py" in readme
    assert "template_current_baseline.py" in readme
    assert "template_3stage.py" in readme
    assert "AI_STRATEGY_CONTRACT.md" in readme
    assert "factor_engine/ranking/signal" in readme
    assert "buy_cond=True" in readme
    assert "rolling(center=True)" in readme
    assert "market_feature_source_col" not in _template_text()
    assert "market_rank_ascending" not in _template_text()
    assert "use_market_rank" not in _template_text()
    assert "market_rank_feature_col" not in _template_text()
    assert "market_rank_passthrough_cols" not in _template_text()
