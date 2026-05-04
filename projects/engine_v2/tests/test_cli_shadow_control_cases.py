from __future__ import annotations

import pytest

from engine_v2.adapters.cli import run_shadow_case


pytestmark = pytest.mark.unit


def test_gtc_resting_priority_case_freezes_resting_queue_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_resting_priority_queue_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_queue_priority"
    assert manifest["coverage"]["trade_pattern"] == "gtc_resting_queue"
    assert manifest["input_summary"]["gtc_order_count"] == 1
    assert manifest["input_summary"]["control_request_count"] == 0
    assert manifest["input_summary"]["replace_request_count"] == 0
    assert manifest["input_summary"]["max_volume_fraction"] == pytest.approx(0.5)
    assert [row["order_id"] for row in v1_result["fills"]] == ["buy-gtc-resting", "buy-day-new"]
    assert [row["order_id"] for row in v2_result["fills"]] == ["buy-gtc-resting", "buy-day-new"]
    assert [row["quantity"] for row in v1_result["fills"]] == [4.0, 1.0]
    assert [row["quantity"] for row in v2_result["fills"]] == [4.0, 1.0]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["partial_fill_volume_cap"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["partial_fill_volume_cap"]
    assert v2_result["fills"][0]["metadata"]["priority_trade_date"] == "2024-01-02"
    assert v2_result["fills"][1]["metadata"]["bar_liquidity_before"] == pytest.approx(1.0)
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_replace_priority_reset_case_freezes_control_order_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_priority_reset_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_replace_priority_reset"
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_priority_reset"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 1
    assert manifest["input_summary"]["cancel_request_count"] == 0
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == ["replace_acknowledged"]
    assert [row["event_type"] for row in v2_result["events"]] == ["replace_acknowledged"]
    assert v1_result["events"][0]["metadata"]["target_order_id"] == "buy-gtc-root"
    assert v2_result["events"][0]["metadata"]["target_order_id"] == "buy-gtc-root"
    assert [row["order_id"] for row in v1_result["fills"]] == ["buy-gtc-resting-old", "buy-gtc-leaf"]
    assert [row["order_id"] for row in v2_result["fills"]] == ["buy-gtc-resting-old", "buy-gtc-leaf"]
    assert [row["quantity"] for row in v1_result["fills"]] == [4.0, 2.0]
    assert [row["quantity"] for row in v2_result["fills"]] == [4.0, 2.0]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["gtc_expired", "order_replaced"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["gtc_expired", "order_replaced"]
    assert v2_result["fills"][0]["metadata"]["priority_trade_date"] == "2024-01-01"
    assert v2_result["fills"][1]["metadata"]["priority_trade_date"] == "2024-01-02"
    assert v2_result["fills"][1]["metadata"]["lineage_root_order_id"] == "buy-gtc-root"
    assert v2_result["rejections"][1]["metadata"]["replacement_order_id"] == "buy-gtc-leaf"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_cancel_acknowledged_case_freezes_control_event_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_cancel_acknowledged_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_cancel_ack"
    assert manifest["coverage"]["trade_pattern"] == "gtc_cancel_ack"
    assert manifest["input_summary"]["gtc_order_count"] == 1
    assert manifest["input_summary"]["control_request_count"] == 1
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 0
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == ["cancel_acknowledged"]
    assert [row["event_type"] for row in v2_result["events"]] == ["cancel_acknowledged"]
    assert v1_result["events"][0]["metadata"]["target_order_id"] == "buy-gtc-cancelled"
    assert v2_result["events"][0]["metadata"]["target_order_id"] == "buy-gtc-cancelled"
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["order_cancelled"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["order_cancelled"]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_modify_in_place_case_freezes_control_event_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_modify_in_place_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_modify_ack"
    assert manifest["coverage"]["trade_pattern"] == "gtc_modify_in_place"
    assert manifest["coverage"]["orderbook_shape"] == "open_only_volume_cap"
    assert manifest["input_summary"]["gtc_order_count"] == 2
    assert manifest["input_summary"]["control_request_count"] == 1
    assert manifest["input_summary"]["cancel_request_count"] == 0
    assert manifest["input_summary"]["replace_request_count"] == 0
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == ["modify_acknowledged"]
    assert [row["event_type"] for row in v2_result["events"]] == ["modify_acknowledged"]
    assert v1_result["events"][0]["metadata"]["target_order_id"] == "buy-gtc-target"
    assert v2_result["events"][0]["metadata"]["target_order_id"] == "buy-gtc-target"
    assert v1_result["events"][0]["metadata"]["new_requested_quantity"] == pytest.approx(8.0)
    assert v2_result["events"][0]["metadata"]["new_requested_quantity"] == pytest.approx(8.0)
    assert v1_result["events"][0]["metadata"]["new_limit_price"] == pytest.approx(10.2)
    assert v2_result["events"][0]["metadata"]["new_limit_price"] == pytest.approx(10.2)
    assert v1_result["events"][0]["metadata"]["modify_priority_preserved"] is True
    assert v2_result["events"][0]["metadata"]["modify_priority_preserved"] is True
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-target", 3.0),
        ("buy-gtc-target", 5.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-target", 3.0),
        ("buy-gtc-target", 5.0),
    ]
    assert v1_result["rejections"] == []
    assert v2_result["rejections"] == []
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_modify_then_replace_same_day_case_freezes_mixed_lineage_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_modify_then_replace_same_day_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_modify_replace_crossover"
    assert manifest["coverage"]["trade_pattern"] == "gtc_modify_then_replace_same_day"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 2
    assert manifest["input_summary"]["cancel_request_count"] == 0
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "modify_acknowledged",
        "replace_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "modify_acknowledged",
        "replace_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-root",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-root",
    ]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["order_replaced"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["order_replaced"]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [("buy-gtc-replacement", 7.0)]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [("buy-gtc-replacement", 7.0)]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_modify_replace_cancel_same_day_case_freezes_mixed_cancel_runtime_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_modify_replace_cancel_same_day_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_modify_replace_cancel_same_day"
    assert manifest["coverage"]["trade_pattern"] == "gtc_modify_replace_cancel_same_day"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "modify_acknowledged",
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "modify_acknowledged",
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-root",
        "buy-gtc-replacement",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-root",
        "buy-gtc-replacement",
    ]
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "order_cancelled",
        "order_replaced",
    ]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_multi_modify_then_cancel_case_freezes_control_runtime_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_multi_modify_then_cancel_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_multi_modify_cancel"
    assert manifest["coverage"]["trade_pattern"] == "gtc_multi_modify_then_cancel"
    assert manifest["coverage"]["orderbook_shape"] == "open_only_volume_cap"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 0
    assert manifest["input_summary"]["modify_request_count"] == 2
    assert [row["event_type"] for row in v1_result["events"]] == [
        "modify_acknowledged",
        "modify_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "modify_acknowledged",
        "modify_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["metadata"].get("new_requested_quantity") for row in v1_result["events"][:2]] == [11.0, 9.0]
    assert [row["metadata"].get("new_requested_quantity") for row in v2_result["events"][:2]] == [11.0, 9.0]
    assert [row["metadata"].get("new_limit_price") for row in v1_result["events"][:2]] == [10.2, 10.3]
    assert [row["metadata"].get("new_limit_price") for row in v2_result["events"][:2]] == [10.2, 10.3]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-target",
        "buy-gtc-target",
        "buy-gtc-target",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-target",
        "buy-gtc-target",
        "buy-gtc-target",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-target", 4.0),
        ("buy-gtc-target", 3.0),
        ("buy-gtc-target", 1.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-target", 4.0),
        ("buy-gtc-target", 3.0),
        ("buy-gtc-target", 1.0),
    ]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["order_cancelled"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["order_cancelled"]
    assert v1_result["summary"]["end_equity"] == pytest.approx(202.5)
    assert v2_result["summary"]["end_equity"] == pytest.approx(202.5)


def test_gtc_replace_then_cancel_new_leaf_case_freezes_control_runtime_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_then_cancel_new_leaf_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_replace_cancel_leaf"
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_then_cancel_new_leaf"
    assert manifest["input_summary"]["gtc_order_count"] == 2
    assert manifest["input_summary"]["control_request_count"] == 2
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
    ]
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "order_cancelled",
        "order_replaced",
    ]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_stale_cancel_ignored_case_freezes_stale_lineage_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_stale_cancel_ignored_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_stale_cancel_ignore"
    assert manifest["coverage"]["trade_pattern"] == "gtc_stale_cancel_ignored"
    assert manifest["input_summary"]["gtc_order_count"] == 2
    assert manifest["input_summary"]["control_request_count"] == 2
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == ["replace_acknowledged"]
    assert [row["event_type"] for row in v2_result["events"]] == ["replace_acknowledged"]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == ["buy-gtc-root"]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == ["buy-gtc-root"]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["order_replaced"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["order_replaced"]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [("buy-gtc-leaf", 9.0)]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [("buy-gtc-leaf", 9.0)]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_stale_modify_ignored_case_freezes_stale_lineage_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_stale_modify_ignored_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_stale_modify_ignore"
    assert manifest["coverage"]["trade_pattern"] == "gtc_stale_modify_ignored"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 2
    assert manifest["input_summary"]["cancel_request_count"] == 0
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == ["replace_acknowledged"]
    assert [row["event_type"] for row in v2_result["events"]] == ["replace_acknowledged"]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["order_replaced"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["order_replaced"]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [("buy-gtc-leaf", 9.0)]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [("buy-gtc-leaf", 9.0)]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_stale_competing_replace_ignored_case_freezes_stale_lineage_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_stale_competing_replace_ignored_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_stale_competing_replace"
    assert manifest["coverage"]["trade_pattern"] == "gtc_stale_competing_replace_ignored"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 2
    assert manifest["input_summary"]["cancel_request_count"] == 0
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == ["replace_acknowledged"]
    assert [row["event_type"] for row in v2_result["events"]] == ["replace_acknowledged"]
    assert [row["order_id"] for row in v1_result["events"]] == ["buy-gtc-mid"]
    assert [row["order_id"] for row in v2_result["events"]] == ["buy-gtc-mid"]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["order_replaced"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["order_replaced"]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [("buy-gtc-mid", 9.0)]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [("buy-gtc-mid", 9.0)]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_multi_replace_chain_case_freezes_lineage_runtime_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_multi_replace_chain_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_multi_replace_chain"
    assert manifest["coverage"]["trade_pattern"] == "gtc_multi_replace_chain"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 2
    assert manifest["input_summary"]["cancel_request_count"] == 0
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "replace_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "replace_acknowledged",
    ]
    assert [row["order_id"] for row in v1_result["events"]] == ["buy-gtc-mid", "buy-gtc-leaf"]
    assert [row["order_id"] for row in v2_result["events"]] == ["buy-gtc-mid", "buy-gtc-leaf"]
    assert [row["reason_code"] for row in v1_result["rejections"]] == [
        "order_replaced",
        "order_replaced",
    ]
    assert [row["reason_code"] for row in v2_result["rejections"]] == [
        "order_replaced",
        "order_replaced",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [("buy-gtc-leaf", 8.0)]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [("buy-gtc-leaf", 8.0)]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_replace_modify_residual_case_freezes_mixed_lineage_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_modify_residual_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_replace_modify_residual"
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_modify_residual"
    assert manifest["coverage"]["orderbook_shape"] == "open_only_volume_cap"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 2
    assert manifest["input_summary"]["cancel_request_count"] == 0
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "modify_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "modify_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
    ]
    assert [row["reason_code"] for row in v1_result["rejections"]] == ["order_replaced"]
    assert [row["reason_code"] for row in v2_result["rejections"]] == ["order_replaced"]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-root", 3.0),
        ("buy-gtc-leaf", 2.0),
        ("buy-gtc-leaf", 3.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-root", 3.0),
        ("buy-gtc-leaf", 2.0),
        ("buy-gtc-leaf", 3.0),
    ]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_replace_modify_cancel_residual_case_freezes_mixed_cancel_runtime_parity(tmp_path) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_modify_cancel_residual_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_replace_modify_cancel_residual"
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_modify_cancel_residual"
    assert manifest["coverage"]["orderbook_shape"] == "open_only_volume_cap"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "modify_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "modify_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
        "buy-gtc-leaf",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
        "buy-gtc-leaf",
    ]
    assert [row["metadata"].get("new_requested_quantity") for row in v1_result["events"][1:2]] == [8.0]
    assert [row["metadata"].get("new_requested_quantity") for row in v2_result["events"][1:2]] == [8.0]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-root", 3.0),
        ("buy-gtc-leaf", 2.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-root", 3.0),
        ("buy-gtc-leaf", 2.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "order_cancelled",
        "order_replaced",
    ]
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_replace_cancel_then_stale_root_rejected_case_freezes_post_cancel_target_resolution_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_cancel_then_stale_root_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_replace_cancel_stale_root_rejected"
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_cancel_stale_root_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 2
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 2
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
    ]
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "cancel-stale-root-after-terminal"
    assert invalid_v2["order_id"] == "cancel-stale-root-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "inactive_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "inactive_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "cancel"
    assert invalid_v2["metadata"]["control_action_kind"] == "cancel"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_replace_cancel_then_incompatible_stale_root_replace_rejected_case_freezes_terminal_precedence_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_cancel_then_incompatible_stale_root_replace_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_replace_cancel_incompatible_stale_root_replace_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_cancel_incompatible_stale_root_replace_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "incompatible_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "incompatible_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "incompatible_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "incompatible_control_target")
    assert invalid_v1["order_id"] == "replace-stale-root-wrong-side-after-terminal"
    assert invalid_v2["order_id"] == "replace-stale-root-wrong-side-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "incompatible_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "incompatible_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "replace"
    assert invalid_v2["metadata"]["control_action_kind"] == "replace"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_replace_cancel_then_stale_root_replace_rejected_case_freezes_terminal_target_boundary_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_cancel_then_stale_root_replace_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_replace_cancel_stale_root_replace_rejected"
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_cancel_stale_root_replace_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
    ]
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "replace-stale-root-after-terminal"
    assert invalid_v2["order_id"] == "replace-stale-root-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "inactive_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "inactive_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "replace"
    assert invalid_v2["metadata"]["control_action_kind"] == "replace"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_target_cancel_rejected_case_freezes_terminal_precedence_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_target_cancel_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_post_cancel_future_target_cancel_rejected"
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_future_target_cancel_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 2
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-future", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-future", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "cancel-future-resting-order"
    assert invalid_v2["order_id"] == "cancel-future-resting-order"
    assert invalid_v1["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "cancel"
    assert invalid_v2["metadata"]["control_action_kind"] == "cancel"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_target_modify_rejected_case_freezes_future_action_matrix_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_target_modify_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_future_target_modify_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_future_target_modify_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 4
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-future", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-future", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "modify-future-resting-order"
    assert invalid_v2["order_id"] == "modify-future-resting-order"
    assert invalid_v1["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "modify"
    assert invalid_v2["metadata"]["control_action_kind"] == "modify"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_target_replace_rejected_case_freezes_future_action_matrix_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_target_replace_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_future_target_replace_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_future_target_replace_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 4
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-future", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-future", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "replace-future-resting-order"
    assert invalid_v2["order_id"] == "replace-future-resting-order"
    assert invalid_v1["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "replace"
    assert invalid_v2["metadata"]["control_action_kind"] == "replace"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_incompatible_target_replace_rejected_case_freezes_terminal_crossover_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_incompatible_target_replace_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_future_incompatible_target_replace_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_future_incompatible_target_replace_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 4
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-future-incompatible-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-future-incompatible-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "replace-future-incompatible-target"
    assert invalid_v2["order_id"] == "replace-future-incompatible-target"
    assert invalid_v1["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "replace"
    assert invalid_v2["metadata"]["control_action_kind"] == "replace"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_unsupported_target_cancel_rejected_case_freezes_terminal_crossover_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_unsupported_target_cancel_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_future_unsupported_target_cancel_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_future_unsupported_target_cancel_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 2
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 2
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-day-future-unsupported-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-day-future-unsupported-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "cancel-future-unsupported-target"
    assert invalid_v2["order_id"] == "cancel-future-unsupported-target"
    assert invalid_v1["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "cancel"
    assert invalid_v2["metadata"]["control_action_kind"] == "cancel"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected_case_freezes_terminal_multibranch_action_matrix_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected"
    )
    assert (
        manifest["coverage"]["trade_pattern"]
        == "gtc_post_cancel_future_unsupported_incompatible_target_cancel_rejected"
    )
    assert manifest["input_summary"]["gtc_order_count"] == 2
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 2
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-day-future-unsupported-incompatible-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-day-future-unsupported-incompatible-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "cancel-future-unsupported-incompatible-target"
    assert invalid_v2["order_id"] == "cancel-future-unsupported-incompatible-target"
    assert invalid_v1["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "cancel"
    assert invalid_v2["metadata"]["control_action_kind"] == "cancel"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected_case_freezes_terminal_multibranch_action_matrix_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected"
    )
    assert (
        manifest["coverage"]["trade_pattern"]
        == "gtc_post_cancel_future_unsupported_incompatible_target_modify_rejected"
    )
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-day-future-unsupported-incompatible-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-day-future-unsupported-incompatible-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "modify-future-unsupported-incompatible-target"
    assert invalid_v2["order_id"] == "modify-future-unsupported-incompatible-target"
    assert invalid_v1["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "modify"
    assert invalid_v2["metadata"]["control_action_kind"] == "modify"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_incompatible_target_modify_rejected_case_freezes_terminal_multibranch_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_incompatible_target_modify_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_future_incompatible_target_modify_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_future_incompatible_target_modify_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 4
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-future-incompatible-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-future-incompatible-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "modify-future-incompatible-target"
    assert invalid_v2["order_id"] == "modify-future-incompatible-target"
    assert invalid_v1["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "future_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "modify"
    assert invalid_v2["metadata"]["control_action_kind"] == "modify"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected_case_freezes_terminal_multibranch_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected"
    )
    assert (
        manifest["coverage"]["trade_pattern"]
        == "gtc_post_cancel_future_unsupported_incompatible_target_replace_rejected"
    )
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-day-future-unsupported-incompatible-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-day-future-unsupported-incompatible-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "replace-future-unsupported-incompatible-target"
    assert invalid_v2["order_id"] == "replace-future-unsupported-incompatible-target"
    assert invalid_v1["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "replace"
    assert invalid_v2["metadata"]["control_action_kind"] == "replace"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_missing_target_cancel_rejected_case_freezes_target_kind_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_missing_target_cancel_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_post_cancel_missing_target_cancel_rejected"
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_missing_target_cancel_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 2
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 2
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "cancel-missing-target-after-terminal"
    assert invalid_v2["order_id"] == "cancel-missing-target-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "missing_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "missing_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "cancel"
    assert invalid_v2["metadata"]["control_action_kind"] == "cancel"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_missing_target_replace_rejected_case_freezes_target_action_matrix_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_missing_target_replace_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_missing_target_replace_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_missing_target_replace_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "replace-missing-target-after-terminal"
    assert invalid_v2["order_id"] == "replace-missing-target-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "missing_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "missing_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "replace"
    assert invalid_v2["metadata"]["control_action_kind"] == "replace"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_missing_target_modify_rejected_case_freezes_target_action_matrix_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_missing_target_modify_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_missing_target_modify_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_missing_target_modify_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert v1_result["fills"] == []
    assert v2_result["fills"] == []
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "modify-missing-target-after-terminal"
    assert invalid_v2["order_id"] == "modify-missing-target-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "missing_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "missing_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "modify"
    assert invalid_v2["metadata"]["control_action_kind"] == "modify"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_unsupported_target_cancel_rejected_case_freezes_target_kind_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_unsupported_target_cancel_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_unsupported_target_cancel_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_unsupported_target_cancel_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 2
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 2
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-day-unsupported-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-day-unsupported-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "cancel-unsupported-target-after-terminal"
    assert invalid_v2["order_id"] == "cancel-unsupported-target-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "cancel"
    assert invalid_v2["metadata"]["control_action_kind"] == "cancel"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_unsupported_target_modify_rejected_case_freezes_target_action_matrix_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_unsupported_target_modify_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_unsupported_target_modify_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_unsupported_target_modify_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-day-unsupported-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-day-unsupported-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "modify-unsupported-target-after-terminal"
    assert invalid_v2["order_id"] == "modify-unsupported-target-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "modify"
    assert invalid_v2["metadata"]["control_action_kind"] == "modify"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_post_cancel_unsupported_target_replace_rejected_case_freezes_target_action_matrix_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_post_cancel_unsupported_target_replace_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_post_cancel_unsupported_target_replace_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_post_cancel_unsupported_target_replace_rejected"
    assert manifest["input_summary"]["gtc_order_count"] == 3
    assert manifest["input_summary"]["control_request_count"] == 3
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 0
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "cancel_acknowledged",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-day-unsupported-target", 4.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-day-unsupported-target", 4.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "replace-unsupported-target-after-terminal"
    assert invalid_v2["order_id"] == "replace-unsupported-target-after-terminal"
    assert invalid_v1["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "unsupported_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "replace"
    assert invalid_v2["metadata"]["control_action_kind"] == "replace"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_replace_modify_cancel_then_inactive_leaf_rejected_case_freezes_post_cancel_target_resolution_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert manifest["coverage"]["portfolio_shape"] == "single_symbol_gtc_replace_modify_cancel_inactive_leaf_rejected"
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_modify_cancel_inactive_leaf_rejected"
    assert manifest["coverage"]["orderbook_shape"] == "open_only_volume_cap"
    assert manifest["input_summary"]["gtc_order_count"] == 4
    assert manifest["input_summary"]["control_request_count"] == 4
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 1
    assert manifest["input_summary"]["modify_request_count"] == 2
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "modify_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "modify_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
        "buy-gtc-leaf",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
        "buy-gtc-leaf",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-root", 3.0),
        ("buy-gtc-leaf", 2.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-root", 3.0),
        ("buy-gtc-leaf", 2.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "modify-cancelled-leaf"
    assert invalid_v2["order_id"] == "modify-cancelled-leaf"
    assert invalid_v1["metadata"]["target_lookup_status"] == "inactive_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "inactive_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "modify"
    assert invalid_v2["metadata"]["control_action_kind"] == "modify"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)


def test_gtc_replace_modify_cancel_then_inactive_leaf_replace_rejected_case_freezes_terminal_target_boundary_parity(
    tmp_path,
) -> None:
    artifacts = run_shadow_case(
        case_id="legacy_next_open_gtc_replace_modify_cancel_then_inactive_leaf_replace_rejected_parity",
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
    assert diff["sections"]["events"]["status"] == "match"
    assert diff["sections"]["rejections"]["status"] == "match"
    assert (
        manifest["coverage"]["portfolio_shape"]
        == "single_symbol_gtc_replace_modify_cancel_inactive_leaf_replace_rejected"
    )
    assert manifest["coverage"]["trade_pattern"] == "gtc_replace_modify_cancel_inactive_leaf_replace_rejected"
    assert manifest["coverage"]["orderbook_shape"] == "open_only_volume_cap"
    assert manifest["input_summary"]["gtc_order_count"] == 4
    assert manifest["input_summary"]["control_request_count"] == 4
    assert manifest["input_summary"]["cancel_request_count"] == 1
    assert manifest["input_summary"]["replace_request_count"] == 2
    assert manifest["input_summary"]["modify_request_count"] == 1
    assert [row["event_type"] for row in v1_result["events"]] == [
        "replace_acknowledged",
        "modify_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["event_type"] for row in v2_result["events"]] == [
        "replace_acknowledged",
        "modify_acknowledged",
        "cancel_acknowledged",
    ]
    assert [row["metadata"].get("target_order_id") for row in v1_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
        "buy-gtc-leaf",
    ]
    assert [row["metadata"].get("target_order_id") for row in v2_result["events"]] == [
        "buy-gtc-root",
        "buy-gtc-leaf",
        "buy-gtc-leaf",
    ]
    assert [(row["order_id"], row["quantity"]) for row in v1_result["fills"]] == [
        ("buy-gtc-root", 3.0),
        ("buy-gtc-leaf", 2.0),
    ]
    assert [(row["order_id"], row["quantity"]) for row in v2_result["fills"]] == [
        ("buy-gtc-root", 3.0),
        ("buy-gtc-leaf", 2.0),
    ]
    assert sorted(row["reason_code"] for row in v1_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    assert sorted(row["reason_code"] for row in v2_result["rejections"]) == [
        "invalid_control_target",
        "order_cancelled",
        "order_replaced",
    ]
    invalid_v1 = next(row for row in v1_result["rejections"] if row["reason_code"] == "invalid_control_target")
    invalid_v2 = next(row for row in v2_result["rejections"] if row["reason_code"] == "invalid_control_target")
    assert invalid_v1["order_id"] == "replace-cancelled-leaf"
    assert invalid_v2["order_id"] == "replace-cancelled-leaf"
    assert invalid_v1["metadata"]["target_lookup_status"] == "inactive_target"
    assert invalid_v2["metadata"]["target_lookup_status"] == "inactive_target"
    assert invalid_v1["metadata"]["control_action_kind"] == "replace"
    assert invalid_v2["metadata"]["control_action_kind"] == "replace"
    assert v1_result["summary"]["end_equity"] == pytest.approx(200.0)
    assert v2_result["summary"]["end_equity"] == pytest.approx(200.0)
