from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai.v2_rule_generator import (
    V2RuleGenerator,
    extract_rule_overrides_json,
    write_rule_module,
)
from ai.cli import _path_to_module
from app.engine_v2_rule_loader import load_engine_v2_rule_profile
from tools.v2_rule_acceptance_matrix import run_rule_profile_smoke


pytestmark = pytest.mark.unit


class DummyLLMClient:
    def __init__(self, response: str) -> None:
        self.response = response
        self.messages = None

    def chat(self, messages, *, temperature=0.2, max_tokens=2500):
        self.messages = messages
        return self.response


def test_extract_rule_overrides_json_accepts_fenced_json() -> None:
    payload = extract_rule_overrides_json(
        """
```json
{"portfolio": {"policy": "sequential_entry", "entry_mode": "sequential_entry"}}
```
"""
    )

    assert payload == {
        "portfolio": {
            "policy": "sequential_entry",
            "entry_mode": "sequential_entry",
        }
    }


def test_extract_rule_overrides_json_rejects_metadata() -> None:
    with pytest.raises(ValueError, match="metadata"):
        extract_rule_overrides_json('{"metadata": {"approval_status": "approved"}}')


def test_v2_rule_generator_builds_compilable_rule_profile() -> None:
    response = json.dumps(
        {
            "portfolio": {
                "policy": "sequential_entry",
                "entry_mode": "sequential_entry",
                "top_n": 3,
                "max_positions": 3,
                "sizing_method": "equal_weight",
                "cash_allocation": "buying_power_equal_weight",
                "allow_position_expansion": False,
                "entry_capacity_mode": "fixed_slots",
                "replacement_policy": "exit_releases_slot",
                "add_position_mode": "disabled",
                "max_add_count": 0,
                "add_sizing_mode": "same_as_entry",
                "reduce_mode": "signal_exit",
                "rebalance_mode": "disabled",
            }
        }
    )
    client = DummyLLMClient(response)
    generator = V2RuleGenerator(client, repo_root=Path(__file__).resolve().parents[1])

    result = generator.generate("按信号顺序逐笔建仓，最多3只。", owner="test_ai")

    profile = result["approved_profile"]
    assert profile.metadata.approval_status == "approved"
    assert profile.portfolio["policy"] == "sequential_entry"
    assert result["compiled_rules"].audit_manifest["portfolio_policy"]["policy"] == "sequential_entry"
    assert client.messages is not None
    assert "authoring contract" in client.messages[1]["content"]


def test_v2_rule_generator_can_generate_current_v1_default_rule_profile_subset() -> None:
    response = json.dumps(
        {
            "portfolio": {
                "policy": "topn_equal_weight",
                "entry_mode": "batch_topn",
                "top_n": 4,
                "max_positions": 4,
                "sizing_method": "equal_weight",
                "cash_allocation": "buying_power_equal_weight",
                "allow_position_expansion": False,
                "entry_capacity_mode": "fixed_slots",
                "replacement_policy": "exit_releases_slot",
                "add_position_mode": "disabled",
                "max_add_count": 0,
                "add_sizing_mode": "same_as_entry",
                "reduce_mode": "signal_exit",
                "rebalance_mode": "disabled",
            },
            "execution": {
                "timing": "next_open",
                "buy_timing": "next_open",
                "sell_timing": "signal_close",
                "supported_order_types": ["market", "limit"],
                "supported_tif": ["day", "ioc", "fok", "gtc"],
                "lot_size": 100,
                "slippage_bps": 5.0,
                "volume_limit_enabled": True,
                "max_volume_fraction": 0.1,
                "open_col": "open",
                "buy_price_col": "ask_price",
                "sell_price_col": "bid_price",
                "buy_volume_col": "ask_volume",
                "sell_volume_col": "bid_volume",
            },
            "fees_taxes": {
                "commission_rate": 0.0003,
                "min_commission": 5.0,
                "stamp_duty_rate": 0.0005,
                "fee_rounding_policy": "exact_float",
                "tax_rounding_policy": "exact_float",
            },
            "settlement": {
                "sell_cash_settlement_lag": 1,
                "cash_release_policy": "next_trade_day",
            },
        }
    )
    generator = V2RuleGenerator(DummyLLMClient(response), repo_root=Path(__file__).resolve().parents[1])

    result = generator.generate(
        "生成当前V1默认交易规则：TopN=4，固定4槽位，买入次日开盘，卖出信号日收盘，A股费用滑点。",
        owner="test_ai",
    )

    profile = result["approved_profile"]
    bundle = result["compiled_rules"]
    policy_manifest = bundle.audit_manifest["portfolio_policy"]

    assert profile.portfolio["policy"] == "topn_equal_weight"
    assert policy_manifest["top_n"] == 4
    assert policy_manifest["max_positions"] == 4
    assert policy_manifest["entry_capacity_mode"] == "fixed_slots"
    assert policy_manifest["replacement_policy"] == "exit_releases_slot"
    assert policy_manifest["buy_timing"] == "next_open"
    assert policy_manifest["sell_timing"] == "signal_close"
    assert bundle.execution_policy.buy_timing == "next_open"
    assert bundle.execution_policy.sell_timing == "signal_close"
    assert bundle.broker_rule_profile.commission_rate == pytest.approx(0.0003)
    assert bundle.broker_rule_profile.min_commission == pytest.approx(5.0)
    assert bundle.broker_rule_profile.stamp_duty_rate == pytest.approx(0.0005)
    assert bundle.broker_rule_profile.slippage_bps == pytest.approx(5.0)
    assert bundle.broker_rule_profile.lot_size == 100
    assert bundle.execution_policy.min_commission == pytest.approx(5.0)
    assert bundle.run_spec_overrides["sell_cash_settlement_lag"] == 1


def test_v2_rule_generator_builds_score_weighted_managed_exit_rule_profile() -> None:
    response = json.dumps(
        {
            "portfolio": {
                "policy": "score_weighted_topn",
                "entry_mode": "batch_topn",
                "top_n": 4,
                "max_positions": 4,
                "sizing_method": "equal_weight",
                "cash_allocation": "buying_power_equal_weight",
                "allow_position_expansion": False,
                "entry_capacity_mode": "fixed_slots",
                "replacement_policy": "exit_releases_slot",
                "add_position_mode": "disabled",
                "max_add_count": 0,
                "add_sizing_mode": "same_as_entry",
                "reduce_mode": "signal_exit",
                "rebalance_mode": "disabled",
                "managed_exit_mode": "hold_n_days_or_take_profit_stop_loss",
                "hold_n_days": 10,
                "take_profit_pct": 0.15,
                "stop_loss_pct": 0.08,
            }
        }
    )
    generator = V2RuleGenerator(DummyLLMClient(response), repo_root=Path(__file__).resolve().parents[1])

    result = generator.generate(
        "按分数加权Top4建仓，最多4只，持仓10天或止盈15%或止损8%卖出。",
        owner="test_ai",
    )

    profile = result["approved_profile"]
    manifest = result["compiled_rules"].audit_manifest["portfolio_policy"]
    assert profile.portfolio["policy"] == "score_weighted_topn"
    assert manifest["policy"] == "score_weighted_topn"
    assert manifest["managed_exit_mode"] == "hold_n_days_or_take_profit_stop_loss"
    assert manifest["hold_n_days"] == 10
    assert manifest["take_profit_pct"] == pytest.approx(0.15)
    assert manifest["stop_loss_pct"] == pytest.approx(0.08)


def test_v2_rule_generator_builds_trailing_stop_cooldown_rule_profile() -> None:
    response = json.dumps(
        {
            "portfolio": {
                "policy": "score_weighted_topn",
                "entry_mode": "batch_topn",
                "top_n": 4,
                "max_positions": 4,
                "managed_exit_mode": "disabled",
                "trailing_stop_pct": 0.10,
                "cooldown_after_exit_days": 3,
            }
        }
    )
    generator = V2RuleGenerator(DummyLLMClient(response), repo_root=Path(__file__).resolve().parents[1])

    result = generator.generate("按分数加权Top4，回撤10%移动止损，卖出后3个交易日不重入。", owner="test_ai")

    manifest = result["compiled_rules"].audit_manifest["portfolio_policy"]
    assert manifest["policy"] == "score_weighted_topn"
    assert manifest["managed_exit_mode"] == "disabled"
    assert manifest["trailing_stop_pct"] == pytest.approx(0.10)
    assert manifest["cooldown_after_exit_days"] == 3


def test_v2_rule_generator_rejects_current_v1_only_legacy_fields() -> None:
    response = json.dumps(
        {
            "portfolio": {
                "policy": "topn_equal_weight",
                "entry_mode": "batch_topn",
                "top_n": 4,
                "max_positions": 4,
                "sizing_method": "equal_weight",
                "cash_allocation": "buying_power_equal_weight",
                "allow_position_expansion": False,
                "entry_capacity_mode": "fixed_slots",
                "replacement_policy": "exit_releases_slot",
                "add_position_mode": "disabled",
                "max_add_count": 0,
                "add_sizing_mode": "same_as_entry",
                "reduce_mode": "signal_exit",
                "rebalance_mode": "disabled",
                "slot_assignment_mode": "round_robin",
            },
            "execution": {
                "timing": "next_open",
                "buy_timing": "next_open",
                "sell_timing": "signal_close",
                "shift_t1_sell": True,
            },
            "fees_taxes": {
                "commission_rate": 0.0003,
                "stamp_duty_rate": 0.0005,
                "min_commission": 5.0,
            },
        }
    )
    generator = V2RuleGenerator(DummyLLMClient(response), repo_root=Path(__file__).resolve().parents[1])

    with pytest.raises(Exception, match="unsupported keys"):
        generator.generate("精确生成V1 legacy round_robin槽位、T+1顺延。")


def test_v2_rule_generator_builds_pyramid_add_rule_profile() -> None:
    response = json.dumps(
        {
            "portfolio": {
                "policy": "pyramid_add",
                "entry_mode": "pyramid_add",
                "top_n": 4,
                "max_positions": 4,
                "sizing_method": "equal_weight",
                "cash_allocation": "buying_power_equal_weight",
                "allow_position_expansion": False,
                "entry_capacity_mode": "fixed_slots",
                "replacement_policy": "exit_releases_slot",
                "add_position_mode": "pyramid",
                "max_add_count": 2,
                "add_sizing_mode": "fixed_pct",
                "reduce_mode": "signal_exit",
                "rebalance_mode": "disabled",
                "pyramid_step_pct": 0.05,
                "pyramid_add_pct": 0.25,
            }
        }
    )
    generator = V2RuleGenerator(DummyLLMClient(response), repo_root=Path(__file__).resolve().parents[1])

    result = generator.generate("盈利后金字塔加仓。", owner="test_ai")
    manifest = result["compiled_rules"].audit_manifest["portfolio_policy"]

    assert manifest["policy"] == "pyramid_add"
    assert manifest["add_position_mode"] == "pyramid"
    assert manifest["pyramid_step_pct"] == pytest.approx(0.05)
    assert manifest["pyramid_add_pct"] == pytest.approx(0.25)


def test_write_rule_module_round_trips_through_root_loader(tmp_path: Path) -> None:
    generator = V2RuleGenerator(DummyLLMClient("{}"), repo_root=Path(__file__).resolve().parents[1])
    result = generator.generate("保持默认A股交易规则。", owner="test_ai")
    target = tmp_path / "ai_v2_rule.py"

    written = write_rule_module(result["approved_profile"], target)
    loaded = load_engine_v2_rule_profile(str(written), repo_root=Path(__file__).resolve().parents[1])

    assert loaded.metadata.template_id == "cn_a_share_cash_v1"
    assert loaded.metadata.approval_status == "approved"
    assert loaded.portfolio["policy"] == "topn_equal_weight"


def test_generated_v2_rule_profile_passes_runtime_smoke() -> None:
    response = json.dumps(
        {
            "portfolio": {
                "policy": "score_weighted_topn",
                "entry_mode": "batch_topn",
                "top_n": 4,
                "max_positions": 4,
                "managed_exit_mode": "take_profit_stop_loss",
                "take_profit_pct": 0.15,
                "stop_loss_pct": 0.08,
            }
        }
    )
    generator = V2RuleGenerator(DummyLLMClient(response), repo_root=Path(__file__).resolve().parents[1])

    result = generator.generate("按分数加权Top4，止盈15%，止损8%。", owner="test_ai")
    record = run_rule_profile_smoke(result["approved_profile"], rule_reference="generated_unit_rule")

    assert record["status"] == "completed"
    assert record["rule_reference"] == "generated_unit_rule"
    assert record["portfolio_policy"]["policy"] == "score_weighted_topn"
    assert record["rule_profile_summary"]["portfolio_policy"] == "score_weighted_topn"


def test_cli_path_to_module_only_returns_importable_module_paths() -> None:
    assert _path_to_module(Path("strategies/templates/v2_rule_template.py")) == (
        "strategies.templates.v2_rule_template"
    )
    assert _path_to_module(Path("output/ai_runs/v2_rules/my-rule.py")) is None
