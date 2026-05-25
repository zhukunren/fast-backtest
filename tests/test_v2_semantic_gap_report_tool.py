from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "tools" / "v2_semantic_gap_report.py"


def _load_tool_module():
    spec = importlib.util.spec_from_file_location("v2_semantic_gap_report", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_classify_semantic_gap_marks_intent_generation_gap() -> None:
    tool = _load_tool_module()

    gap = tool.classify_semantic_gap(
        v2={
            "record": {
                "metrics": {"final_net_value": 1.0, "max_drawdown": 0.0},
                "stage_diagnostics": {"v2_price_frame_skipped_count": 2, "intent_count": 0, "rejection_count": 0},
            },
            "artifact_availability": {
                "topn": {"rows": 0},
                "portfolio_orders": {"rows": 0},
                "portfolio_fills": {"rows": 0},
            },
        },
        v1={
            "record": {"metrics": {"final_net_value": 1.02, "max_drawdown": 0.01}},
            "artifact_availability": {
                "topn": {"rows": 3},
                "trade_segments": {"rows": 3},
            },
        },
    )

    assert gap["primary"] == "intent_generation_gap"
    assert "intent_generation_gap" in gap["categories"]
    assert "signal_or_topn_gap" in gap["categories"]
    assert "io_skip_context" in gap["categories"]
    assert gap["deltas"]["v1_topn_rows"] == 3
    assert gap["deltas"]["v2_intent_count"] == 0
    assert gap["deltas"]["v2_order_rows"] == 0


def test_semantic_gap_reads_native_v2_price_io_diagnostics() -> None:
    tool = _load_tool_module()

    record = {
        "stage_diagnostics": {
            "v2_native_price_frame_requested_count": 10,
            "v2_native_price_frame_loaded_count": 8,
            "v2_native_price_frame_skipped_count": 2,
            "v2_native_price_frame_skipped": [{"symbol": "000001.SZ", "reason": "missing_price"}],
        }
    }

    assert tool._price_io_summary(record) == {
        "requested": 10,
        "loaded": 8,
        "skipped": 2,
        "read_start_date": None,
        "read_end_date": None,
        "skipped_sample": [{"symbol": "000001.SZ", "reason": "missing_price"}],
    }
    assert tool._v2_price_skipped({"record": record}) == 2


def test_build_engine_evidence_projects_native_v2_diagnostics() -> None:
    tool = _load_tool_module()
    record = {
        "status": "completed",
        "metrics": {"final_net_value": 1.02, "max_drawdown": -0.01},
        "stage_diagnostics": {
            "intent_count": 1,
            "intent_side_counts": {"long": 1},
            "intent_head": [
                {"trade_date": "2025-03-03", "symbol": "301001.SZ", "side": "long", "score": 1.5}
            ],
            "broker_report": [
                {
                    "order_id": "order-1",
                    "trade_date": "2025-03-03",
                    "symbol": "301001.SZ",
                    "side": "buy",
                    "status": "filled",
                    "order_requested_quantity": 100,
                    "filled_quantity": 100,
                }
            ],
            "trade_log": [
                {
                    "order_id": "order-1",
                    "trade_date": "2025-03-04",
                    "symbol": "301001.SZ",
                    "side": "buy",
                    "quantity": 100,
                    "price": 10.0,
                }
            ],
            "rejections": [
                {
                    "order_id": "order-2",
                    "trade_date": "2025-03-05",
                    "symbol": "301002.SZ",
                    "side": "buy",
                    "stage": "portfolio",
                    "reason_code": "insufficient_cash",
                    "requested_quantity": 0,
                }
            ],
            "curve": [{"trade_date": "2025-03-03", "equity": 1000000}],
        },
    }
    session_run = type("SessionRun", (), {"record": record, "outcome": None})()

    evidence = tool.build_engine_evidence(session_run, max_records=10)

    assert evidence["artifact_availability"]["portfolio_intents"]["rows"] == 1
    assert evidence["artifact_availability"]["portfolio_orders"]["rows"] == 1
    assert evidence["artifact_availability"]["portfolio_fills"]["rows"] == 1
    assert evidence["artifact_availability"]["rejections_detail"]["rows"] == 1
    assert evidence["artifact_availability"]["portfolio_daily_state"]["rows"] == 1
    assert evidence["entry_intent_keys"] == [{"trade_date": "2025-03-03", "stock_code": "301001.SZ"}]
    assert evidence["fills_summary"]["head"][0]["stock_code"] == "301001.SZ"
    assert evidence["rejections_summary"]["by_reason"] == [{"reason_code": "insufficient_cash", "count": 1}]
    assert evidence["order_execution_attribution"]["fully_filled_orders"] == 1


def test_classify_semantic_gap_marks_entry_intent_generation_gap_when_only_exit_intents_exist() -> None:
    tool = _load_tool_module()

    gap = tool.classify_semantic_gap(
        v2={
            "record": {
                "metrics": {"final_net_value": 1.0, "max_drawdown": 0.0},
                "stage_diagnostics": {"intent_count": 3, "intent_side_counts": {"exit_long": 3}, "rejection_count": 0},
            },
            "artifact_availability": {
                "topn": {"rows": 0},
                "portfolio_orders": {"rows": 0},
                "portfolio_fills": {"rows": 0},
            },
        },
        v1={
            "record": {"metrics": {"final_net_value": 1.02, "max_drawdown": 0.01}},
            "artifact_availability": {
                "topn": {"rows": 3},
                "trade_segments": {"rows": 3},
            },
        },
    )

    assert gap["primary"] == "entry_intent_generation_gap"
    assert "entry_intent_generation_gap" in gap["categories"]
    assert gap["deltas"]["v2_intent_count"] == 3
    assert gap["deltas"]["v2_entry_intent_count"] == 0


def test_classify_semantic_gap_marks_order_generation_gap_when_entry_intents_exist() -> None:
    tool = _load_tool_module()

    gap = tool.classify_semantic_gap(
        v2={
            "record": {
                "metrics": {"final_net_value": 1.0, "max_drawdown": 0.0},
                "stage_diagnostics": {"intent_count": 3, "intent_side_counts": {"long": 3}, "rejection_count": 0},
            },
            "artifact_availability": {
                "topn": {"rows": 0},
                "portfolio_orders": {"rows": 0},
                "portfolio_fills": {"rows": 0},
            },
        },
        v1={
            "record": {"metrics": {"final_net_value": 1.02, "max_drawdown": 0.01}},
            "artifact_availability": {
                "topn": {"rows": 3},
                "trade_segments": {"rows": 3},
            },
        },
    )

    assert gap["primary"] == "order_generation_gap"
    assert "order_generation_gap" in gap["categories"]
    assert gap["deltas"]["v2_intent_count"] == 3
    assert gap["deltas"]["v2_entry_intent_count"] == 3


def test_classify_semantic_gap_marks_execution_rejection_gap() -> None:
    tool = _load_tool_module()

    gap = tool.classify_semantic_gap(
        v2={
            "record": {
                "metrics": {"final_net_value": 1.03, "max_drawdown": 0.0},
                "stage_diagnostics": {"rejection_count": 2},
            },
            "artifact_availability": {
                "topn": {"rows": 0},
                "portfolio_orders": {"rows": 4},
                "portfolio_fills": {"rows": 2},
            },
        },
        v1={
            "record": {"metrics": {"final_net_value": 1.02, "max_drawdown": 0.02}},
            "artifact_availability": {
                "topn": {"rows": 4},
                "trade_segments": {"rows": 4},
            },
        },
    )

    assert gap["primary"] == "execution_or_rejection_gap"
    assert "execution_or_rejection_gap" in gap["categories"]
    assert gap["deltas"]["v2_rejection_count"] == 2


def test_rejections_summary_reports_reason_stage_side_counts() -> None:
    tool = _load_tool_module()

    summary = tool._rejections_summary(
        tool.pd.DataFrame(
            {
                "trade_date": ["2025-04-24", "2025-04-26"],
                "stock_code": ["688056.SH", "688179.SH"],
                "side": ["buy", "sell"],
                "stage": ["portfolio", "execution"],
                "reason_code": ["insufficient_cash", "gtc_expired"],
                "requested_quantity": [1000, 500],
                "filled_quantity": [200, 0],
                "remaining_quantity": [800, 500],
            }
        ),
        max_records=10,
    )

    assert summary["available"] is True
    assert summary["rows"] == 2
    assert summary["by_reason"] == [
        {"reason_code": "gtc_expired", "count": 1},
        {"reason_code": "insufficient_cash", "count": 1},
    ]
    assert summary["by_stage_reason"] == [
        {"stage": "execution", "reason_code": "gtc_expired", "count": 1},
        {"stage": "portfolio", "reason_code": "insufficient_cash", "count": 1},
    ]
    assert summary["portfolio_sizing_skip_keys"] == [
        {"trade_date": "2025-04-24", "stock_code": "688056.SH"}
    ]
    assert summary["head"][0]["reason_code"] == "insufficient_cash"


def test_order_execution_attribution_marks_partial_fill_with_rejected_remainder() -> None:
    tool = _load_tool_module()

    summary = tool._order_execution_attribution_summary(
        orders_df=tool.pd.DataFrame(
            {
                "order_id": ["order-1"],
                "trade_date": ["2025-04-23"],
                "stock_code": ["688056.SH"],
                "side": ["buy"],
                "reason": ["top_n_entry"],
                "status": ["rejected"],
                "qty": [28100],
                "filled_qty": [1200],
            }
        ),
        fills_df=tool.pd.DataFrame(
            {
                "order_id": ["order-1"],
                "trade_date": ["2025-04-24"],
                "qty": [1200],
            }
        ),
        rejections_df=tool.pd.DataFrame(
            {
                "order_id": ["order-1"],
                "trade_date": ["2025-04-23"],
                "next_bar_trade_date": ["2025-04-24"],
                "reason_code": ["partial_fill_volume_cap"],
                "stage": ["execution"],
                "remaining_quantity": [26900],
            }
        ),
        max_records=10,
    )

    assert summary["available"] is True
    assert summary["rows"] == 1
    assert summary["partial_fill_with_rejected_remainder_orders"] == 1
    assert summary["head"] == [
        {
            "fill_ratio": 1200 / 28100,
            "fill_trade_dates": ["2025-04-24"],
            "filled_quantity": 1200,
            "interpretation": "partial_fill_with_rejected_remainder",
            "order_id": "order-1",
            "order_status": "rejected",
            "order_trade_date": "2025-04-23",
            "reason": "top_n_entry",
            "rejected_quantity": 26900,
            "rejection_execution_dates": ["2025-04-24"],
            "rejection_reason_codes": ["partial_fill_volume_cap"],
            "rejection_stages": ["execution"],
            "rejection_trade_dates": ["2025-04-23"],
            "requested_quantity": 28100,
            "side": "buy",
            "stock_code": "688056.SH",
            "unaccounted_quantity": 0,
        }
    ]


def test_segments_summary_reports_legacy_chinese_trade_dates() -> None:
    tool = _load_tool_module()

    summary = tool._segments_summary(
        tool.pd.DataFrame(
            {
                "stock_code": ["688056.SH", "688179.SH"],
                "买入日": ["2025-04-23", "2025-04-25"],
                "卖出日": ["2025-04-25", "2025-04-29"],
                "盈亏": [0.01, -0.02],
            }
        ),
        max_records=10,
    )

    assert summary["by_entry_date"] == [
        {"count": 1, "date": "2025-04-23"},
        {"count": 1, "date": "2025-04-25"},
    ]
    assert summary["by_exit_date"] == [
        {"count": 1, "date": "2025-04-25"},
        {"count": 1, "date": "2025-04-29"},
    ]
    assert summary["by_entry_exit_date"] == [
        {"count": 1, "entry_date": "2025-04-23", "exit_date": "2025-04-25"},
        {"count": 1, "entry_date": "2025-04-25", "exit_date": "2025-04-29"},
    ]
    assert summary["head"][0]["买入日"] == "2025-04-23"


def test_accessor_frame_allow_empty_keeps_rejection_artifact_schema() -> None:
    tool = _load_tool_module()

    df = tool.pd.DataFrame(columns=["trade_date", "stock_code", "reason_code"])
    result = type(
        "Result",
        (),
        {"portfolio_rejections_df_or_none": lambda self: df},
    )()

    assert tool._accessor_frame(result, "portfolio_rejections_df_or_none") is None
    assert tool._accessor_frame_allow_empty(result, "portfolio_rejections_df_or_none") is df


def test_rule_profile_summary_reports_volume_limit_contract() -> None:
    tool = _load_tool_module()

    summary = tool._rule_profile_summary(
        {
            "stage_diagnostics": {
                "rule_profile_template_id": "cn_a_share_cash_v1",
                "rule_profile_template_version": 1,
                "rule_profile_runtime_mode": "long_only",
                "rule_volume_limit_enabled": False,
                "rule_max_volume_fraction": 0.05,
                "rule_lot_size": 100,
            },
        }
    )

    assert summary["available"] is True
    assert summary["template_id"] == "cn_a_share_cash_v1"
    assert summary["volume_limit_enabled"] is False
    assert summary["max_volume_fraction"] == 0.05


def test_cash_position_guard_summary_reports_guard_families_and_head_fields() -> None:
    tool = _load_tool_module()

    summary = tool._cash_position_guard_summary(
        tool.pd.DataFrame(
            {
                "trade_date": ["2025-04-25", "2025-04-29"],
                "stock_code": ["688179.SH", "300765.SZ"],
                "side": ["buy", "buy"],
                "reason_code": ["partial_fill_cash_limit", "insufficient_cash"],
                "requested_quantity": [74200, 25300],
                "filled_quantity": [72300, None],
                "remaining_quantity": [1900, None],
                "max_cash_qty": [72300, 0],
                "max_position_qty": [74200, 25300],
                "available_cash_before": [123.0, 20.0],
                "buying_power_before": [579.0, 20.0],
            }
        ),
        max_records=10,
    )

    assert summary["by_guard_family"] == [
        {"guard_family": "cash", "reason_code": "insufficient_cash", "count": 1},
        {"guard_family": "cash", "reason_code": "partial_fill_cash_limit", "count": 1},
    ]
    assert summary["head"][0]["max_cash_qty"] == 72300
    assert summary["head"][0]["buying_power_before"] == 579.0


def test_cashflow_transition_summary_reports_fill_cash_chain() -> None:
    tool = _load_tool_module()

    summary = tool._cashflow_transition_summary(
        tool.pd.DataFrame(
            {
                "trade_date": ["2025-04-28"],
                "stock_code": ["688179.SH"],
                "side": ["buy"],
                "qty": [72300],
                "cash_delta": [-972585.0],
                "settled_cash_before": [1089.36],
                "pending_proceeds_before": [972680.26],
                "buying_power_before": [973769.62],
                "settled_cash_after": [556.53],
                "pending_proceeds_after": [0.0],
                "buying_power_after": [556.53],
                "position_quantity_before": [0.0],
                "position_quantity_after": [72300.0],
                "partial_fill": [True],
                "unfilled_quantity": [1900],
            }
        ),
        max_records=10,
    )

    assert summary["available"] is True
    assert summary["head"][0]["pending_proceeds_before"] == 972680.26
    assert summary["head"][0]["buying_power_after"] == 556.53
    assert summary["head"][0]["position_quantity_after"] == 72300.0


def test_daily_state_summary_reports_holdings_and_cash_state() -> None:
    tool = _load_tool_module()

    summary = tool._daily_state_summary(
        tool.pd.DataFrame(
            {
                "trade_date": ["2025-04-24", "2025-04-28"],
                "active_position_count": [1, 0],
                "active_symbols": ["688056.SH,688179.SH", ""],
                "settled_cash": [1089.36, 0.0],
                "available_cash": [1089.36, 0.0],
                "pending_proceeds": [0.0, 556.53],
                "buying_power": [1089.36, 556.53],
                "position_value": [998000.0, 0.0],
                "equity": [999089.36, 556.53],
                "sum_net_value": [0.99908936, 0.00055653],
            }
        ),
        max_records=10,
    )

    assert summary["available"] is True
    assert summary["max_active_position_count"] == 1
    assert summary["unique_active_symbols"] == 2
    assert summary["final_active_position_count"] == 0
    assert summary["final_pending_proceeds"] == 556.53
    assert summary["run_end_pending_proceeds"] is True
    assert summary["head"][0]["active_symbols"] == "688056.SH,688179.SH"


def test_classify_semantic_gap_observation_includes_rejection_reason_counts() -> None:
    tool = _load_tool_module()

    gap = tool.classify_semantic_gap(
        v2={
            "record": {
                "metrics": {"final_net_value": 1.03, "max_drawdown": 0.0},
                "stage_diagnostics": {"rejection_count": 2},
            },
            "artifact_availability": {
                "topn": {"rows": 0},
                "portfolio_orders": {"rows": 4},
                "portfolio_fills": {"rows": 2},
            },
            "rejections_summary": {
                "by_reason": [{"reason_code": "partial_fill_volume_cap", "count": 2}],
            },
            "order_execution_attribution": {
                "available": True,
                "partial_fill_with_rejected_remainder_orders": 2,
                "fully_filled_orders": 0,
                "zero_fill_rejected_orders": 0,
                "open_unfilled_or_skipped_orders": 0,
            },
            "rule_profile_summary": {
                "available": True,
                "volume_limit_enabled": False,
                "max_volume_fraction": 0.05,
            },
            "cash_position_guard_summary": {
                "by_guard_family": [
                    {"guard_family": "cash", "reason_code": "partial_fill_cash_limit", "count": 2}
                ],
            },
        },
        v1={
            "record": {"metrics": {"final_net_value": 1.02, "max_drawdown": 0.02}},
            "artifact_availability": {
                "topn": {"rows": 4},
                "trade_segments": {"rows": 4},
            },
        },
    )

    assert gap["primary"] == "execution_or_rejection_gap"
    assert any("reason_counts=partial_fill_volume_cap=2" in item for item in gap["observations"])
    assert any("partial_fill_with_rejected_remainder_orders=2" in item for item in gap["observations"])
    assert any("rule_profile=volume_limit_enabled=False,max_volume_fraction=0.05" in item for item in gap["observations"])
    assert any("guard_families=cash:partial_fill_cash_limit=2" in item for item in gap["observations"])


def test_selection_overlap_summary_reports_intent_and_order_differences() -> None:
    tool = _load_tool_module()

    summary = tool._selection_overlap_summary(
        v1_topn_df=tool.pd.DataFrame(
            {
                "trade_date": ["2025-04-23", "2025-04-25"],
                "stock_code": ["688056.SH", "688179.SH"],
            }
        ),
        v2_intents_df=tool.pd.DataFrame(
            {
                "trade_date": ["2025-04-10", "2025-04-23"],
                "stock_code": ["301156.SZ", "688056.SH"],
                "side": ["long", "long"],
            }
        ),
        v2_orders_df=tool.pd.DataFrame(
            {
                "trade_date": ["2025-04-10"],
                "stock_code": ["301156.SZ"],
                "side": ["buy"],
            }
        ),
        max_records=10,
    )

    assert summary["intent_overlap_count"] == 1
    assert summary["intent_extra_in_v2"] == [{"trade_date": "2025-04-10", "stock_code": "301156.SZ"}]
    assert summary["intent_missing_from_v2"] == [{"trade_date": "2025-04-25", "stock_code": "688179.SH"}]
    assert summary["order_overlap_count"] == 0
    assert summary["order_extra_in_v2"] == [{"trade_date": "2025-04-10", "stock_code": "301156.SZ"}]


def test_classify_semantic_gap_marks_topn_selection_alignment_gap() -> None:
    tool = _load_tool_module()

    gap = tool.classify_semantic_gap(
        v2={
            "record": {
                "metrics": {"final_net_value": 1.0, "max_drawdown": 0.0},
                "stage_diagnostics": {
                    "intent_count": 2,
                    "intent_side_counts": {"long": 2},
                    "rejection_count": 0,
                },
            },
            "artifact_availability": {
                "topn": {"rows": 0},
                "portfolio_intents": {"rows": 2},
                "portfolio_orders": {"rows": 2},
                "portfolio_fills": {"rows": 2},
            },
            "selection_overlap": {
                "intent_overlap_count": 1,
                "intent_extra_in_v2": [{"trade_date": "2025-04-10", "stock_code": "301156.SZ"}],
                "intent_missing_from_v2": [],
                "order_overlap_count": 1,
                "order_extra_in_v2": [],
                "order_missing_from_v2": [],
            },
        },
        v1={
            "record": {"metrics": {"final_net_value": 1.0, "max_drawdown": 0.0}},
            "artifact_availability": {
                "topn": {"rows": 2},
                "trade_segments": {"rows": 2},
            },
        },
    )

    assert gap["primary"] == "topn_selection_alignment_gap"
    assert "topn_selection_alignment_gap" in gap["categories"]
    assert gap["deltas"]["v2_intent_rows"] == 2


def test_classify_semantic_gap_treats_aligned_intents_missing_orders_as_order_gap() -> None:
    tool = _load_tool_module()

    gap = tool.classify_semantic_gap(
        v2={
            "record": {
                "metrics": {"final_net_value": 1.0, "max_drawdown": 0.0},
                "stage_diagnostics": {
                    "intent_count": 3,
                    "intent_side_counts": {"long": 3},
                    "rejection_count": 0,
                },
            },
            "artifact_availability": {
                "topn": {"rows": 3},
                "portfolio_intents": {"rows": 3},
                "portfolio_orders": {"rows": 2},
                "portfolio_fills": {"rows": 2},
            },
            "selection_overlap": {
                "intent_overlap_count": 3,
                "intent_extra_in_v2": [],
                "intent_missing_from_v2": [],
                "order_overlap_count": 2,
                "order_extra_in_v2": [],
                "order_missing_from_v2": [{"trade_date": "2025-04-29", "stock_code": "300765.SZ"}],
            },
        },
        v1={
            "record": {"metrics": {"final_net_value": 1.0, "max_drawdown": 0.0}},
            "artifact_availability": {
                "topn": {"rows": 3},
                "trade_segments": {"rows": 3},
            },
        },
    )

    assert gap["primary"] == "order_generation_gap"
    assert "topn_selection_alignment_gap" not in gap["categories"]
    assert "order_generation_gap" in gap["categories"]


def test_classify_semantic_gap_treats_portfolio_cash_skip_as_sizing_gap() -> None:
    tool = _load_tool_module()

    gap = tool.classify_semantic_gap(
        v2={
            "record": {
                "metrics": {"final_net_value": 1.0, "max_drawdown": 0.0},
                "stage_diagnostics": {
                    "intent_count": 3,
                    "intent_side_counts": {"long": 3},
                    "rejection_count": 1,
                },
            },
            "artifact_availability": {
                "topn": {"rows": 3},
                "portfolio_intents": {"rows": 3},
                "portfolio_orders": {"rows": 2},
                "portfolio_fills": {"rows": 2},
            },
            "selection_overlap": {
                "intent_overlap_count": 3,
                "intent_extra_in_v2": [],
                "intent_missing_from_v2": [],
                "order_overlap_count": 2,
                "order_extra_in_v2": [],
                "order_missing_from_v2": [{"trade_date": "2025-04-29", "stock_code": "300765.SZ"}],
            },
            "rejections_summary": {
                "head": [],
                "portfolio_sizing_skip_keys": [
                    {"trade_date": "2025-04-29", "stock_code": "300765.SZ"}
                ],
            },
        },
        v1={
            "record": {"metrics": {"final_net_value": 1.0, "max_drawdown": 0.0}},
            "artifact_availability": {
                "topn": {"rows": 3},
                "trade_segments": {"rows": 2},
            },
        },
    )

    assert gap["primary"] == "portfolio_sizing_gap"
    assert "order_generation_gap" not in gap["categories"]
    assert "portfolio_sizing_gap" in gap["categories"]


def test_summarize_gap_report_counts_categories() -> None:
    tool = _load_tool_module()

    summary = tool.summarize_gap_report(
        [
            {"gap_classification": {"primary": "order_generation_gap", "categories": ["order_generation_gap"]}},
            {"gap_classification": {"primary": "order_generation_gap", "categories": ["order_generation_gap", "io_skip_context"]}},
        ]
    )

    assert summary["case_count"] == 2
    assert summary["primary_counts"]["order_generation_gap"] == 2
    assert summary["category_counts"]["io_skip_context"] == 1
