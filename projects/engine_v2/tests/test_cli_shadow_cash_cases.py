from __future__ import annotations

import json

import pytest

from engine_v2.adapters.cli import run_shadow_case


pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("case_id", "expected_kind", "expected_focus"),
    (
        ("legacy_next_open_hold", "not_applicable", "not_applicable"),
        (
            "legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity",
            "benign_parity",
            "same_day_proceeds_reuse",
        ),
        (
            "legacy_next_open_pending_proceeds_carry_at_run_end_divergence",
            "divergence_only",
            "run_end_pending_proceeds_carry",
        ),
        (
            "legacy_next_open_settlement_lag_two_day_carry_divergence",
            "divergence_then_convergence",
            "settlement_lag_two_day_carry",
        ),
        (
            "legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence",
            "divergence_only",
            "run_end_pending_proceeds_carry",
        ),
        (
            "legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence",
            "divergence_then_convergence",
            "settlement_lag_two_day_carry",
        ),
    ),
)
def test_case_manifest_freezes_cash_runtime_contract_family(
    tmp_path,
    case_id: str,
    expected_kind: str,
    expected_focus: str,
) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = json.loads((artifacts.output_dir / "case_manifest.json").read_text(encoding="utf-8"))

    assert manifest["case_id"] == case_id
    assert manifest["cash_runtime_contract"]["kind"] == expected_kind
    assert manifest["cash_runtime_contract"]["focus"] == expected_focus
    assert isinstance(manifest["cash_runtime_contract"]["summary"], str)
    assert manifest["cash_runtime_contract"]["summary"]


@pytest.mark.parametrize(
    ("case_id", "expected_kind", "expected_focus"),
    (
        ("legacy_next_open_hold", "not_applicable", "not_applicable"),
        (
            "legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity",
            "benign_parity",
            "same_day_proceeds_reuse",
        ),
        (
            "legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence",
            "divergence_only",
            "run_end_pending_proceeds_carry",
        ),
        (
            "legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence",
            "divergence_then_convergence",
            "same_day_proceeds_pending_bucket_order",
        ),
    ),
)
def test_case_manifest_freezes_exact_order_cash_runtime_contract_family(
    tmp_path,
    case_id: str,
    expected_kind: str,
    expected_focus: str,
) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = json.loads((artifacts.output_dir / "case_manifest.json").read_text(encoding="utf-8"))

    assert manifest["case_id"] == case_id
    assert manifest["exact_order_cash_runtime_contract"]["kind"] == expected_kind
    assert manifest["exact_order_cash_runtime_contract"]["focus"] == expected_focus
    assert isinstance(manifest["exact_order_cash_runtime_contract"]["summary"], str)
    assert manifest["exact_order_cash_runtime_contract"]["summary"]


@pytest.mark.parametrize(
    ("case_id", "expected_kind", "expected_focus"),
    (
        ("legacy_next_open_hold", "not_applicable", "not_applicable"),
        (
            "legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity",
            "benign_parity",
            "same_day_cash_chain_partial_fill",
        ),
        (
            "legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence",
            "divergence_then_convergence",
            "same_day_multi_order_funding_chain",
        ),
    ),
)
def test_case_manifest_freezes_exact_order_multi_order_contract_family(
    tmp_path,
    case_id: str,
    expected_kind: str,
    expected_focus: str,
) -> None:
    artifacts = run_shadow_case(
        case_id=case_id,
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = json.loads((artifacts.output_dir / "case_manifest.json").read_text(encoding="utf-8"))

    assert manifest["case_id"] == case_id
    assert manifest["exact_order_multi_order_contract"]["kind"] == expected_kind
    assert manifest["exact_order_multi_order_contract"]["focus"] == expected_focus
    assert isinstance(manifest["exact_order_multi_order_contract"]["summary"], str)
    assert manifest["exact_order_multi_order_contract"]["summary"]


def test_multi_symbol_same_day_proceeds_case_freezes_portfolio_parity_and_pending_proceeds_evidence(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_round_trip_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_reuse"
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)


def test_multi_symbol_trade_function_same_day_proceeds_round_trip_parity_freezes_adapter_generated_broker_bridge_surface(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_round_trip_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"] is None
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "round_trip"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_reuse"
    assert manifest["coverage"]["orderbook_shape"] == "open_only"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 4
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert list(manifest["input_summary"]["directions"]) == ["buy", "sell", "buy", "sell"]
    assert len(v1_result["fills"]) == 4
    assert len(v2_result["fills"]) == 4
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    for section_name in ("summary", "curve", "orders", "fills", "events", "rejections", "ledger"):
        assert diff["sections"][section_name]["category"] == "expected_parity"
        assert diff["sections"][section_name]["status"] == "match"


def test_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence_freezes_hidden_funding_path_before_later_convergence(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_mixed_source_reentry"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_mixed_source_reentry"
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v1_result["ledger"][4]["market_value_long"] == pytest.approx(1090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["market_value_long"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence_freezes_partial_mixed_source_consumption_priority(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_settled_cash_precedence"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_settled_cash_precedence"
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(490.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(490.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(600.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(490.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(600.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_order_same_day_funding_chain_divergence_freezes_same_day_chain_continuity_after_partial_mixed_source_buy(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_order_same_day_funding_chain_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_order_same_day_funding_chain"
    assert manifest["coverage"]["trade_pattern"] == "same_day_multi_order_funding_chain"
    assert manifest["coverage"]["cash_shape"] == "same_day_multi_order_funding_chain"
    assert manifest["input_summary"]["uses_fixed_orders"] is True
    assert manifest["input_summary"]["fixed_order_count"] == 8
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ", "DDD.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 4
    assert [row["symbol"] for row in v1_result["fills"]] == [
        "AAA.SZ",
        "AAA.SZ",
        "BBB.SZ",
        "BBB.SZ",
        "CCC.SZ",
        "DDD.SZ",
        "CCC.SZ",
        "DDD.SZ",
    ]
    assert [row["side"] for row in v1_result["fills"]] == [
        "buy",
        "sell",
        "buy",
        "sell",
        "buy",
        "buy",
        "sell",
        "sell",
    ]
    assert [row["symbol"] for row in v2_result["fills"]] == [
        "AAA.SZ",
        "AAA.SZ",
        "BBB.SZ",
        "BBB.SZ",
        "CCC.SZ",
        "DDD.SZ",
        "CCC.SZ",
        "DDD.SZ",
    ]
    assert [row["side"] for row in v2_result["fills"]] == [
        "buy",
        "sell",
        "buy",
        "sell",
        "buy",
        "buy",
        "sell",
        "sell",
    ]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1_000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1_090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1_090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["buying_power_before"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(90.0)
    assert v2_result["fills"][6]["metadata"]["settled_cash_before"] == pytest.approx(90.0)
    assert v2_result["fills"][6]["metadata"]["pending_proceeds_before"] == pytest.approx(0.0)
    assert v2_result["fills"][6]["metadata"]["pending_proceeds_after"] == pytest.approx(600.0)
    assert v2_result["fills"][7]["metadata"]["settled_cash_before"] == pytest.approx(90.0)
    assert v2_result["fills"][7]["metadata"]["pending_proceeds_before"] == pytest.approx(600.0)
    assert v2_result["fills"][7]["metadata"]["buying_power_before"] == pytest.approx(690.0)
    assert v2_result["fills"][7]["metadata"]["pending_proceeds_after"] == pytest.approx(1_000.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1_090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1_090.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(90.0)
    assert v1_result["ledger"][5]["cash"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(90.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(90.0)
    assert v2_result["ledger"][4]["market_value_long"] == pytest.approx(1_000.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(1_000.0)
    assert v2_result["ledger"][5]["available_cash"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["buying_power"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_topn_same_day_funding_chain_divergence_freezes_policy_generated_same_day_chain_continuity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_topn_same_day_funding_chain_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_same_day_funding_chain"
    assert manifest["coverage"]["trade_pattern"] == "topn_same_day_multi_order_funding_chain"
    assert manifest["coverage"]["cash_shape"] == "topn_same_day_multi_order_funding_chain"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ", "DDD.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 4
    assert manifest["input_summary"]["top_n"] == 2
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v1_result["fills"]] == [
        ("AAA.SZ", "buy", 10.0),
        ("AAA.SZ", "sell", 10.0),
        ("BBB.SZ", "buy", 3.0),
        ("BBB.SZ", "sell", 3.0),
        ("CCC.SZ", "buy", 1.0),
        ("DDD.SZ", "buy", 5.0),
        ("CCC.SZ", "sell", 1.0),
        ("DDD.SZ", "sell", 5.0),
    ]
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v2_result["fills"]] == [
        ("AAA.SZ", "buy", 10.0),
        ("AAA.SZ", "sell", 10.0),
        ("BBB.SZ", "buy", 3.0),
        ("BBB.SZ", "sell", 3.0),
        ("CCC.SZ", "buy", 1.0),
        ("DDD.SZ", "buy", 5.0),
        ("CCC.SZ", "sell", 1.0),
        ("DDD.SZ", "sell", 5.0),
    ]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1_000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1_090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1_090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["buying_power_before"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(90.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1_090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(90.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(1_000.0)
    assert v2_result["ledger"][5]["available_cash"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["buying_power"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_trade_function_topn_same_day_funding_chain_divergence_freezes_adapter_generated_chain_continuity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_trade_function_topn_same_day_funding_chain_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_same_day_funding_chain"
    assert manifest["coverage"]["trade_pattern"] == "topn_same_day_multi_order_funding_chain"
    assert manifest["coverage"]["cash_shape"] == "topn_same_day_multi_order_funding_chain"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 8
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ", "DDD.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 4
    assert manifest["input_summary"]["top_n"] == 2
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v1_result["fills"]] == [
        ("AAA.SZ", "buy", 10.0),
        ("AAA.SZ", "sell", 10.0),
        ("BBB.SZ", "buy", 3.0),
        ("BBB.SZ", "sell", 3.0),
        ("CCC.SZ", "buy", 1.0),
        ("DDD.SZ", "buy", 5.0),
        ("CCC.SZ", "sell", 1.0),
        ("DDD.SZ", "sell", 5.0),
    ]
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v2_result["fills"]] == [
        ("AAA.SZ", "buy", 10.0),
        ("AAA.SZ", "sell", 10.0),
        ("BBB.SZ", "buy", 3.0),
        ("BBB.SZ", "sell", 3.0),
        ("CCC.SZ", "buy", 1.0),
        ("DDD.SZ", "buy", 5.0),
        ("CCC.SZ", "sell", 1.0),
        ("DDD.SZ", "sell", 5.0),
    ]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1_000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1_090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1_090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["buying_power_before"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(90.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1_090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(90.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(1_000.0)
    assert v2_result["ledger"][5]["available_cash"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["buying_power"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_topn_same_day_funding_chain_divergence_freezes_exact_order_topn_chain_continuity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_topn_same_day_funding_chain_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_same_day_funding_chain"
    assert manifest["coverage"]["trade_pattern"] == "topn_same_day_multi_order_funding_chain"
    assert manifest["coverage"]["cash_shape"] == "topn_same_day_multi_order_funding_chain"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 8
    assert manifest["input_summary"]["requested_order_sequence_count"] == 8
    assert manifest["input_summary"]["requested_quantity_count"] == 8
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ", "DDD.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 4
    assert manifest["input_summary"]["top_n"] == 2
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v1_result["fills"]] == [
        ("AAA.SZ", "buy", 10.0),
        ("AAA.SZ", "sell", 10.0),
        ("BBB.SZ", "buy", 3.0),
        ("BBB.SZ", "sell", 3.0),
        ("CCC.SZ", "buy", 1.0),
        ("DDD.SZ", "buy", 5.0),
        ("CCC.SZ", "sell", 1.0),
        ("DDD.SZ", "sell", 5.0),
    ]
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v2_result["fills"]] == [
        ("AAA.SZ", "buy", 10.0),
        ("AAA.SZ", "sell", 10.0),
        ("BBB.SZ", "buy", 3.0),
        ("BBB.SZ", "sell", 3.0),
        ("CCC.SZ", "buy", 1.0),
        ("DDD.SZ", "buy", 5.0),
        ("CCC.SZ", "sell", 1.0),
        ("DDD.SZ", "sell", 5.0),
    ]
    assert [row["metadata"]["requested_order_sequence"] for row in v2_result["orders"]] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert [row["metadata"]["requested_quantity"] for row in v2_result["orders"]] == [10.0, 10.0, 3.0, 3.0, 1.0, 5.0, 1.0, 5.0]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1_000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1_090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1_090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["buying_power_before"] == pytest.approx(590.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(90.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1_090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(90.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(1_000.0)
    assert v2_result["ledger"][5]["available_cash"] == pytest.approx(90.0)
    assert v2_result["ledger"][5]["buying_power"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1_090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_trade_function_same_day_proceeds_pending_bucket_order_divergence_freezes_adapter_generated_release_order(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_pending_bucket_order_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_pending_bucket_order"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_pending_bucket_order"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 6
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(90.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(90.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(90.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(1000.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence_freezes_adapter_generated_source_priority(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_settled_cash_precedence"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_settled_cash_precedence"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 6
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(490.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(490.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(600.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(490.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(600.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settlement_mix_divergence_freezes_adapter_generated_mixed_runtime_row(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_settlement_mix_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_settlement_mix"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_settlement_mix"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 4
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v1_result["ledger"][2]["cash"] == pytest.approx(100.0)
    assert v1_result["ledger"][3]["cash"] == pytest.approx(1090.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(1090.0)
    assert v1_result["ledger"][5]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][2]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][2]["pending_proceeds"] == pytest.approx(100.0)
    assert v2_result["ledger"][3]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][3]["pending_proceeds"] == pytest.approx(1090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(100.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(990.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(100.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(1090.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_trade_function_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence_freezes_adapter_generated_hidden_funding_path_before_later_convergence(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_mixed_source_reentry"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_mixed_source_reentry"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 6
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v1_result["ledger"][4]["market_value_long"] == pytest.approx(1090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["market_value_long"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence_freezes_adapter_generated_terminal_cash_split(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_run_end_carry_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_run_end_carry"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_run_end_carry"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 4
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1200.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v1_result["ledger"][-1]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][-1]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][-1]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["buying_power"] == pytest.approx(1200.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_trade_function_same_day_proceeds_settlement_lag_runtime_divergence_freezes_adapter_generated_cash_carry_and_convergence(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_trade_function_same_day_proceeds_settlement_lag_runtime_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_settlement_lag_runtime"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_settlement_lag_runtime"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 4
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1200.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v1_result["ledger"][3]["cash"] == pytest.approx(1200.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(1200.0)
    assert v1_result["ledger"][5]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][3]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][3]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(1200.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence_freezes_exact_order_release_order(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_pending_bucket_order_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_exact_order_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_pending_bucket_order"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_pending_bucket_order"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 6
    assert manifest["input_summary"]["requested_quantity_count"] == 6
    assert manifest["input_summary"]["requested_order_sequence_count"] == 6
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][5]["metadata"]["requested_order_sequence"] == 6
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(90.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(90.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(90.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(1000.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_same_day_proceeds_round_trip_parity_freezes_exact_order_benign_same_day_proceeds_surface(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_round_trip_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"] is None
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_exact_order_rotation"
    assert manifest["coverage"]["trade_pattern"] == "round_trip"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_reuse"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 4
    assert manifest["input_summary"]["requested_quantity_count"] == 4
    assert manifest["input_summary"]["requested_order_sequence_count"] == 4
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][3]["metadata"]["requested_order_sequence"] == 4
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    for section_name in ("summary", "curve", "orders", "fills", "events", "rejections", "ledger"):
        assert diff["sections"][section_name]["category"] == "expected_parity"
        assert diff["sections"][section_name]["status"] == "match"


def test_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence_freezes_exact_order_mixed_source_consumption(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_mixed_source_reentry_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_exact_order_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_mixed_source_reentry"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_mixed_source_reentry"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 6
    assert manifest["input_summary"]["requested_quantity_count"] == 6
    assert manifest["input_summary"]["requested_order_sequence_count"] == 6
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][5]["metadata"]["requested_order_sequence"] == 6
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v1_result["ledger"][4]["market_value_long"] == pytest.approx(1090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["market_value_long"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence_freezes_exact_order_source_priority(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settled_cash_precedence_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_exact_order_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_settled_cash_precedence"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_settled_cash_precedence"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 6
    assert manifest["input_summary"]["requested_quantity_count"] == 6
    assert manifest["input_summary"]["requested_order_sequence_count"] == 6
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][5]["metadata"]["requested_order_sequence"] == 6
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["available_cash_before"] == pytest.approx(100.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_after"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(490.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(490.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(490.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(600.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(490.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(600.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence_freezes_exact_order_mixed_runtime_row(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_partial_reuse_settlement_mix_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_exact_order_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_settlement_mix"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_settlement_mix"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 4
    assert manifest["input_summary"]["requested_quantity_count"] == 4
    assert manifest["input_summary"]["requested_order_sequence_count"] == 4
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][3]["metadata"]["requested_order_sequence"] == 4
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v1_result["ledger"][2]["cash"] == pytest.approx(100.0)
    assert v1_result["ledger"][3]["cash"] == pytest.approx(1090.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(1090.0)
    assert v1_result["ledger"][5]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][2]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][2]["pending_proceeds"] == pytest.approx(100.0)
    assert v2_result["ledger"][3]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][3]["pending_proceeds"] == pytest.approx(1090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(100.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(990.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(100.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(1090.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence_freezes_exact_order_terminal_cash_split(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_run_end_carry_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_exact_order_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_run_end_carry"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_run_end_carry"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 4
    assert manifest["input_summary"]["requested_quantity_count"] == 4
    assert manifest["input_summary"]["requested_order_sequence_count"] == 4
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][3]["metadata"]["requested_order_sequence"] == 4
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1200.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v1_result["ledger"][-1]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][-1]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][-1]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["buying_power"] == pytest.approx(1200.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence_freezes_exact_order_cash_carry_and_convergence(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_same_day_proceeds_settlement_lag_runtime_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_exact_order_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_settlement_lag_runtime"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_settlement_lag_runtime"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 4
    assert manifest["input_summary"]["requested_quantity_count"] == 4
    assert manifest["input_summary"]["requested_order_sequence_count"] == 4
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][3]["metadata"]["requested_order_sequence"] == 4
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1200.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v1_result["ledger"][3]["cash"] == pytest.approx(1200.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(1200.0)
    assert v1_result["ledger"][5]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][3]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][3]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(1200.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_same_day_proceeds_pending_bucket_order_divergence_freezes_release_date_consumption_order(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_pending_bucket_order_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_pending_bucket_order"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_pending_bucket_order"
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ", "CCC.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 3
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ", "CCC.SZ", "CCC.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["settled_cash_before"] == pytest.approx(0.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["buying_power_before"] == pytest.approx(1090.0)
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_after"] == pytest.approx(90.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(90.0)
    assert v2_result["fills"][5]["metadata"]["settled_cash_before"] == pytest.approx(90.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(0.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_after"] == pytest.approx(1000.0)
    assert v2_result["ledger"][7]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][7]["pending_proceeds"] == pytest.approx(0.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence_freezes_mixed_cash_and_pending_runtime_row(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_partial_reuse_settlement_mix_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_partial_reuse_settlement_mix"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_partial_reuse_settlement_mix"
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_after"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_before"] == pytest.approx(100.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1090.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1090.0)
    assert v1_result["ledger"][2]["cash"] == pytest.approx(100.0)
    assert v1_result["ledger"][3]["cash"] == pytest.approx(1090.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(1090.0)
    assert v1_result["ledger"][5]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][2]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][2]["pending_proceeds"] == pytest.approx(100.0)
    assert v2_result["ledger"][3]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][3]["pending_proceeds"] == pytest.approx(1090.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(100.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(990.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(100.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(1090.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(1090.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_same_day_proceeds_run_end_carry_divergence_freezes_portfolio_cash_split_without_breaking_execution_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_run_end_carry_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_run_end_carry"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_run_end_carry"
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v1_result["ledger"][-1]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][-1]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][-1]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["buying_power"] == pytest.approx(1200.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence_freezes_single_symbol_terminal_cash_split(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_pending_proceeds_carry_at_run_end_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "run_end_pending_proceeds_carry"
    assert manifest["coverage"]["cash_shape"] == "run_end_pending_proceeds_carry"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["requested_quantity_count"] == 2
    assert manifest["input_summary"]["requested_order_sequence_count"] == 2
    assert manifest["input_summary"]["requested_order_type_counts"] == {"market": 2}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"day": 2}
    assert manifest["input_summary"]["requested_limit_price_count"] == 0
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell"]
    assert len(v2_result["orders"]) == 2
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][1]["metadata"]["requested_order_sequence"] == 2
    assert v2_result["fills"][1]["metadata"]["pending_proceeds_after"] == pytest.approx(120.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(120.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(120.0)
    assert v1_result["ledger"][-1]["cash"] == pytest.approx(120.0)
    assert v2_result["ledger"][-1]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["pending_proceeds"] == pytest.approx(120.0)
    assert v2_result["ledger"][-1]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["buying_power"] == pytest.approx(120.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_exact_order_settlement_lag_two_day_carry_divergence_freezes_single_symbol_cash_carry_and_convergence(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_exact_order_settlement_lag_two_day_carry_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol"
    assert manifest["coverage"]["trade_pattern"] == "settlement_lag_two_day_carry"
    assert manifest["coverage"]["cash_shape"] == "settlement_lag_two_day_carry"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["requested_quantity_count"] == 2
    assert manifest["input_summary"]["requested_order_sequence_count"] == 2
    assert manifest["input_summary"]["requested_order_type_counts"] == {"market": 2}
    assert manifest["input_summary"]["requested_time_in_force_counts"] == {"day": 2}
    assert manifest["input_summary"]["requested_limit_price_count"] == 0
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell"]
    assert len(v2_result["orders"]) == 2
    assert v2_result["orders"][0]["metadata"]["requested_order_sequence"] == 1
    assert v2_result["orders"][1]["metadata"]["requested_order_sequence"] == 2
    assert v2_result["fills"][1]["metadata"]["pending_proceeds_after"] == pytest.approx(120.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(120.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(120.0)
    assert v1_result["ledger"][2]["cash"] == pytest.approx(120.0)
    assert v1_result["ledger"][3]["cash"] == pytest.approx(120.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(120.0)
    assert v2_result["ledger"][2]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][2]["pending_proceeds"] == pytest.approx(120.0)
    assert v2_result["ledger"][2]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][2]["buying_power"] == pytest.approx(120.0)
    assert v2_result["ledger"][3]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][3]["pending_proceeds"] == pytest.approx(120.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(120.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_settlement_lag_two_day_carry_divergence_freezes_multi_day_pending_proceeds_and_later_settlement_convergence(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_settlement_lag_two_day_carry_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_settlement_lag_runtime"
    assert manifest["coverage"]["trade_pattern"] == "settlement_lag_two_day_carry"
    assert manifest["coverage"]["cash_shape"] == "settlement_lag_two_day_carry"
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ"]
    assert v1_result["summary"]["end_equity"] == pytest.approx(120.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(120.0)
    assert v1_result["ledger"][2]["cash"] == pytest.approx(120.0)
    assert v1_result["ledger"][3]["cash"] == pytest.approx(120.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(120.0)
    assert v2_result["fills"][1]["metadata"]["pending_proceeds_after"] == pytest.approx(120.0)
    assert v2_result["ledger"][2]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][2]["pending_proceeds"] == pytest.approx(120.0)
    assert v2_result["ledger"][2]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][2]["buying_power"] == pytest.approx(120.0)
    assert v2_result["ledger"][3]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][3]["pending_proceeds"] == pytest.approx(120.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(120.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence_freezes_intermediate_portfolio_cash_split_before_final_convergence(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_symbol_same_day_proceeds_settlement_lag_runtime_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_symbol_topn_rotation"
    assert manifest["coverage"]["trade_pattern"] == "same_day_proceeds_settlement_lag_runtime"
    assert manifest["coverage"]["cash_shape"] == "same_day_proceeds_settlement_lag_runtime"
    assert manifest["input_summary"]["sell_cash_settlement_lag"] == 2
    assert manifest["input_summary"]["symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert manifest["input_summary"]["symbol_count"] == 2
    assert manifest["input_summary"]["top_n"] == 1
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v1_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "AAA.SZ", "BBB.SZ", "BBB.SZ"]
    assert [row["side"] for row in v2_result["fills"]] == ["buy", "sell", "buy", "sell"]
    assert v2_result["fills"][2]["metadata"]["pending_proceeds_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][2]["metadata"]["buying_power_before"] == pytest.approx(1000.0)
    assert v2_result["fills"][3]["metadata"]["pending_proceeds_after"] == pytest.approx(1200.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(1200.0)
    assert v1_result["ledger"][3]["cash"] == pytest.approx(1200.0)
    assert v1_result["ledger"][4]["cash"] == pytest.approx(1200.0)
    assert v1_result["ledger"][5]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][3]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][3]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][4]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["pending_proceeds"] == pytest.approx(1200.0)
    assert v2_result["ledger"][4]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][4]["buying_power"] == pytest.approx(1200.0)
    assert v2_result["ledger"][5]["cash"] == pytest.approx(1200.0)
    assert v2_result["ledger"][5]["pending_proceeds"] == pytest.approx(0.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_trade_function_multi_order_same_day_funding_chain_divergence_freezes_adapter_generated_exact_order_runtime(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_multi_order_same_day_funding_chain_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert manifest["coverage"]["portfolio_shape"] == "multi_order_same_day_funding_chain"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["raw_signal_count"] == 0
    assert manifest["input_summary"]["signal_count"] == 8
    assert manifest["input_summary"]["requested_quantity_count"] == 8
    assert [row["symbol"] for row in v1_result["fills"]] == [
        "AAA.SZ",
        "AAA.SZ",
        "BBB.SZ",
        "BBB.SZ",
        "CCC.SZ",
        "DDD.SZ",
        "CCC.SZ",
        "DDD.SZ",
    ]
    assert [row["symbol"] for row in v2_result["fills"]] == [
        "AAA.SZ",
        "AAA.SZ",
        "BBB.SZ",
        "BBB.SZ",
        "CCC.SZ",
        "DDD.SZ",
        "CCC.SZ",
        "DDD.SZ",
    ]
    assert v2_result["fills"][4]["metadata"]["pending_proceeds_before"] == pytest.approx(990.0)
    assert v2_result["fills"][5]["metadata"]["pending_proceeds_before"] == pytest.approx(490.0)
    assert diff["sections"]["orders"]["category"] == "intentional_divergence"
    assert diff["sections"]["orders"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"


def test_multi_order_cash_chain_partial_fill_case_freezes_partial_fill_parity_and_rejection(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_multi_order_cash_chain_partial_fill_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "multi_order_same_day_cash_chain"
    assert manifest["coverage"]["cash_shape"] == "same_day_cash_chain_partial_fill"
    assert manifest["input_summary"]["uses_fixed_orders"] is True
    assert manifest["input_summary"]["fixed_order_count"] == 2
    assert manifest["input_summary"]["signal_count"] == 0
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v1_result["fills"]] == [
        ("AAA.SZ", "buy", 8.0),
        ("BBB.SZ", "buy", 2.0),
    ]
    assert [(row["symbol"], row["side"], row["quantity"]) for row in v2_result["fills"]] == [
        ("AAA.SZ", "buy", 8.0),
        ("BBB.SZ", "buy", 2.0),
    ]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["partial_fill_cash_limit"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["partial_fill_cash_limit"]
    assert v2_result["fills"][1]["metadata"]["buying_power_before"] == pytest.approx(20.0)
    assert v2_result["fills"][1]["metadata"]["buying_power_after"] == pytest.approx(0.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(100.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(100.0)


def test_trade_function_multi_order_cash_chain_partial_fill_case_freezes_adapter_generated_exact_order_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_trade_function_multi_order_cash_chain_partial_fill_parity",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    manifest = artifacts.manifest
    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "multi_order_same_day_cash_chain"
    assert manifest["input_summary"]["uses_fixed_orders"] is False
    assert manifest["input_summary"]["portfolio_policy_mode"] == "signal_passthrough"
    assert manifest["input_summary"]["v1_bridge_mode"] == "fixed_orders_from_signal_hints"
    assert manifest["input_summary"]["signal_input_mode"] == "legacy_trade_function"
    assert manifest["input_summary"]["signal_count"] == 2
    assert manifest["input_summary"]["requested_quantity_count"] == 2
    assert [row["symbol"] for row in v1_result["fills"]] == ["AAA.SZ", "BBB.SZ"]
    assert [row["quantity"] for row in v1_result["fills"]] == [8.0, 2.0]
    assert [row["symbol"] for row in v2_result["fills"]] == ["AAA.SZ", "BBB.SZ"]
    assert [row["quantity"] for row in v2_result["fills"]] == [8.0, 2.0]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["partial_fill_cash_limit"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["partial_fill_cash_limit"]
    assert v2_result["orders"][0]["metadata"]["requested_quantity"] == pytest.approx(8.0)
    assert v2_result["orders"][1]["metadata"]["requested_quantity"] == pytest.approx(8.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(100.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(100.0)


def test_pending_proceeds_carry_at_run_end_divergence_freezes_cash_runtime_without_equity_drift(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_pending_proceeds_carry_at_run_end_divergence",
        engine_mode="v2_shadow",
        output_root=tmp_path,
    )

    v1_result = artifacts.v1_result
    v2_result = artifacts.v2_result
    diff = artifacts.shadow_diff

    assert diff["unexpected_diff_count"] == 0
    assert diff["intentional_divergence_explanation"]["status"] == "verified"
    assert v1_result["summary"]["end_equity"] == pytest.approx(120.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(120.0)
    assert v1_result["ledger"][-1]["cash"] == pytest.approx(120.0)
    assert v2_result["ledger"][-1]["cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["pending_proceeds"] == pytest.approx(120.0)
    assert v2_result["ledger"][-1]["available_cash"] == pytest.approx(0.0)
    assert v2_result["ledger"][-1]["buying_power"] == pytest.approx(120.0)
    assert diff["sections"]["summary"]["category"] == "intentional_divergence"
    assert diff["sections"]["summary"]["status"] == "match"
    assert diff["sections"]["curve"]["category"] == "intentional_divergence"
    assert diff["sections"]["curve"]["status"] == "match"
    assert diff["sections"]["fills"]["category"] == "intentional_divergence"
    assert diff["sections"]["fills"]["status"] == "match"
    assert diff["sections"]["ledger"]["category"] == "intentional_divergence"
    assert diff["sections"]["ledger"]["status"] == "match"
