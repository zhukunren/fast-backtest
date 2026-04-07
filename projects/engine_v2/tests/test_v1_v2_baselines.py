from __future__ import annotations

import pytest

from engine_v2 import run_backtest_v2

from baseline_cases import build_baseline_cases


pytestmark = pytest.mark.unit


@pytest.mark.parametrize("case", build_baseline_cases(), ids=lambda case: case.case_id)
def test_v2_baseline_cases_are_stable(case) -> None:
    result = run_backtest_v2(case.request)

    assert len(result.orders) == case.expected_order_count
    assert len(result.fills) == case.expected_fill_count
    assert tuple(event.event_type for event in result.events) == case.expected_event_types
    assert tuple(item.reason_code for item in result.rejections) == case.expected_rejection_codes
    if case.expected_fill_quantities:
        assert tuple(float(fill.quantity) for fill in result.fills) == pytest.approx(case.expected_fill_quantities)
    assert result.ledger[-1].equity == pytest.approx(case.expected_end_equity)
    if case.expected_end_pending_proceeds is not None:
        assert result.ledger[-1].pending_proceeds == pytest.approx(case.expected_end_pending_proceeds)
    if case.expected_end_buying_power is not None:
        assert result.ledger[-1].buying_power == pytest.approx(case.expected_end_buying_power)
    if case.expected_end_available_cash is not None:
        assert result.ledger[-1].available_cash == pytest.approx(case.expected_end_available_cash)
    if case.expected_end_intraday_credit_used is not None:
        assert result.ledger[-1].intraday_credit_used == pytest.approx(case.expected_end_intraday_credit_used)
    if case.expected_end_intraday_credit_headroom is not None:
        assert result.ledger[-1].intraday_credit_headroom == pytest.approx(case.expected_end_intraday_credit_headroom)
    if case.expected_end_margin_loan is not None:
        assert result.ledger[-1].margin_loan == pytest.approx(case.expected_end_margin_loan)
    if case.expected_end_maintenance_margin_requirement is not None:
        assert result.ledger[-1].maintenance_margin_requirement == pytest.approx(
            case.expected_end_maintenance_margin_requirement
        )
    if case.expected_end_maintenance_margin_excess is not None:
        assert result.ledger[-1].maintenance_margin_excess == pytest.approx(case.expected_end_maintenance_margin_excess)
