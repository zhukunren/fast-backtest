from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from backtest.result import (
    CurvePayload,
    LedgerExecutionArtifacts,
    RUN_RESULT_SCHEMA_VERSION,
    compute_curve_metrics,
    merge_ledger_rejections,
)
from tests_support.run_result_factory import curve_result, ledger_execution, target_weight_execution

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[1]


def test_curve_metrics_require_standard_sum_net_value_column() -> None:
    frame = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "net_value": [1.0],
        }
    )

    assert compute_curve_metrics(frame) is None


def test_curve_result_uses_schema_v2_discriminated_payload() -> None:
    frame = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03"]),
            "sum_net_value": [1.0, 1.1],
        }
    )
    result = curve_result(equity_curve=frame, signal_stock_count=3)

    assert result.schema_version == RUN_RESULT_SCHEMA_VERSION == 2
    assert result.request.mode == "curve"
    assert result.request.signal_stock_count == 3
    assert isinstance(result.payload, CurvePayload)
    assert result.payload.equity_curve is frame
    assert result.payload.metrics is not None
    assert result.payload.metrics.final_net_value == pytest.approx(1.1)


def test_curve_metrics_counts_initial_capital_as_the_first_peak() -> None:
    frame = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
            "sum_net_value": [0.99, 1.01, 0.98],
        }
    )

    metrics = compute_curve_metrics(frame)

    assert metrics is not None
    assert metrics.final_net_value == pytest.approx(0.98)
    assert metrics.max_drawdown == pytest.approx(1.0 - 0.98 / 1.01)


def test_ledger_artifacts_expose_rejections_and_daily_state_directly() -> None:
    curve = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(["2024-01-02"]),
            "sum_net_value": [1.0],
        }
    )
    rejections = pd.DataFrame({"reason_code": ["partial_fill_volume_cap"]})
    daily_state = pd.DataFrame({"active_position_count": [1]})
    execution = ledger_execution(
        equity_curve=curve,
        rejections_df=rejections,
        daily_state_df=daily_state,
    )
    result = curve_result(equity_curve=curve, engine_id="broker", execution=execution)

    payload = result.payload
    assert isinstance(payload, CurvePayload)
    assert isinstance(payload.execution, LedgerExecutionArtifacts)
    assert payload.execution.rejections_df is rejections
    assert payload.execution.daily_state_df is daily_state


def test_run_result_has_no_legacy_optional_container_accessors() -> None:
    result = curve_result()

    assert not hasattr(result, "artifacts")
    assert not hasattr(result, "net_value_df_or_none")
    assert not hasattr(result, "portfolio_fills_df_or_none")


def test_dynamic_targets_keep_actual_ledger_and_trade_metrics_separate() -> None:
    from backtest.decisions import TargetWeightProgramArtifacts
    from backtest.orchestration.result_projection import execution_equity_curve, execution_trade_summary

    curve = pd.DataFrame({"trade_date": pd.to_datetime(["2025-01-02"]), "sum_net_value": [1.0]})
    targets = pd.DataFrame({"stock_code": ["AAA.SZ"], "target_weight": [0.8]})
    positions = pd.DataFrame(columns=["stock_code", "qty", "market_value", "actual_weight"])
    snapshots = ({"trade_date": "2025-01-02", "positions": ()},)
    execution = target_weight_execution(
        targets_df=targets, intents_df=pd.DataFrame({"stock_code": ["AAA.SZ"], "status": ["rejected"]}),
        positions_df=positions, equity_curve=curve, daily_position_snapshots=snapshots,
    )
    program = TargetWeightProgramArtifacts(targets, {"max_gross_exposure": 0.8}, "test-plan")
    result = curve_result(engine_id="target_weight", decision_artifacts=program, execution=execution, equity_curve=curve)

    assert isinstance(execution, LedgerExecutionArtifacts)
    assert execution_equity_curve(execution) is curve
    assert execution_trade_summary(execution) is None
    assert execution.fills_df.empty
    assert execution.positions_df.empty
    assert execution.daily_position_snapshots is snapshots
    assert result.payload.decision_artifacts is program
    assert result.payload.metrics.actual_segment_trade_count == 0


def test_result_owner_merges_ledger_rejections_without_legacy_module() -> None:
    assert not (ROOT / "backtest" / "ledger_rejections.py").exists()
    orders = pd.DataFrame(
        [
            {
                "order_id": "order_2",
                "trade_date": "2024-01-03",
                "status": "skipped",
                "reason": "limit_locked",
            },
            {
                "order_id": "order_1",
                "trade_date": "2024-01-02",
                "status": "filled",
                "reason": "",
            },
        ]
    )
    shadow = pd.DataFrame(
        [
            {
                "order_id": "order_3",
                "trade_date": "2024-01-02",
                "status": "rejected",
                "reason": "risk_position_cap",
            }
        ]
    )

    merged = merge_ledger_rejections(orders, shadow)

    assert merged["order_id"].tolist() == ["order_3", "order_2"]
    assert merged["reason"].tolist() == ["risk_position_cap", "limit_locked"]
