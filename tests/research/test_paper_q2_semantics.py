"""Hand-calculated counterexamples for label-definition and cost audits."""

from __future__ import annotations

import pandas as pd
import pytest

from tools.paper_q2_study.label_semantics import label_summary, reconstruct_cycles


def ledger(rows):
    return pd.DataFrame(
        [
            {
                "order_id": f"order_{i + 1}",
                "trade_date": date,
                "stock_code": "A",
                "side": side,
                "qty": qty,
                "cash_delta": cash,
            }
            for i, (date, side, qty, cash) in enumerate(rows)
        ]
    )


def test_unsold_winner_can_change_a_negative_label():
    fills = ledger([("2024-01-02", "buy", 100, -1000)])
    cycles = reconstruct_cycles(fills, {"A": {"qty": 100, "close": 12}}, "2024-01-05")
    assert cycles[0]["cost_projected_return"] == 0
    assert cycles[0]["market_marked_return"] == pytest.approx(0.2)
    assert not label_summary(cycles, 0.02, 0.0, mode="cost_projection")["achieved"]
    assert label_summary(cycles, 0.02, 0.0, mode="market_mark")["achieved"]
    assert not label_summary(cycles, 0.02, 0.0, mode="closed_only")["achieved"]


def test_partial_sales_keep_realized_cash_and_add_no_liquidation_fee():
    fills = ledger([("2024-01-02", "buy", 200, -2000), ("2024-01-03", "sell", 100, 1200)])
    cycle = reconstruct_cycles(fills, {"A": {"qty": 100, "close": 15}}, "2024-01-05")[0]
    assert cycle["remaining_cost_cash"] == 1000
    assert cycle["cost_projected_return"] == pytest.approx(0.1)
    assert cycle["market_marked_return"] == pytest.approx(0.35)
    assert cycle["reported_end_date"] == "2024-01-03"
    assert cycle["market_mark_date"] == "2024-01-05"


def test_closed_only_removes_the_residual_cycle_but_keeps_portfolio_constraints():
    fills = ledger(
        [("2024-01-02", "buy", 100, -1000), ("2024-01-03", "sell", 100, 1100), ("2024-01-04", "buy", 100, -1000)]
    )
    cycles = reconstruct_cycles(fills, {"A": {"qty": 100, "close": 9}}, "2024-01-05")
    assert len(cycles) == 2 and sum(x["closed"] for x in cycles) == 1
    closed = label_summary(cycles, 0.0, 0.1, mode="closed_only")
    assert closed["segments"] == 1 and closed["win_rate"] == 1 and closed["achieved"]
    assert not label_summary(cycles, -0.01, 0.1, mode="closed_only")["achieved"]


def test_missing_numeric_metrics_are_not_imputed_for_no_signal_program():
    assert reconstruct_cycles(pd.DataFrame(), {}, None) == []
    for mode in ("cost_projection", "market_mark", "closed_only"):
        row = label_summary([], None, None, mode=mode)
        assert row["win_rate"] == 0 and row["segments"] == 0 and not row["achieved"]


@pytest.mark.parametrize("terminal", ({}, {"A": {"qty": 99, "close": 12}}, {"A": {"qty": 100, "close": float("nan")}}))
def test_missing_or_inconsistent_terminal_mark_fails_closed(terminal):
    with pytest.raises(ValueError):
        reconstruct_cycles(ledger([("2024-01-02", "buy", 100, -1000)]), terminal, "2024-01-05")


def test_fill_input_order_does_not_change_cycles():
    rows = ledger([("2024-01-02", "buy", 100, -1000), ("2024-01-03", "sell", 100, 1100)])
    assert reconstruct_cycles(rows, {}, "2024-01-05") == reconstruct_cycles(rows.iloc[::-1], {}, "2024-01-05")


def test_crossover_resamples_keep_infinite_and_unestimable_cases():
    from tools.paper_q2_study.semantic_statistics import crossover, summarize_crossovers

    values = [crossover(0.1, 0.2, 5), crossover(0.1, 0.05, 5), crossover(0.0, 0.0, 5), crossover(0.1, 0.1, 5)]
    assert values[0] == ("finite", 20)
    report = summarize_crossovers(values)
    assert report["counts"] == {"finite": 1, "no_finite_positive_crossover": 2, "no_positive_examples": 1}
    assert report["quantiles_among_positive_example_draws_including_infinity"][-1]["kind"] == "infinity"
    assert report["finite_subset_percentiles_conditional"] == [20, 20, 20]


def test_relative_cost_normalization_matches_two_scaled_schedules():
    import numpy as np

    from tools.paper_q2_study.revision_replay import Schedule
    from tools.paper_q2_study.semantic_statistics import relative_counts

    plan = Schedule(np.array([[1.0, 4.0, 7.0]]), np.array([[2.0, 5.0, 8.0]]), np.array([[0.0, 1.0, 1.0]]))
    normalized = relative_counts(plan, plan.rewards, 0.5, [2.0, 6.5, 10.99, 11.0])
    assert normalized.tolist() == [[0, 1, 1, 2]]
    for evaluation_scale, scoring_scale in ((2, 1), (10, 5), (0.5, 0.25)):
        direct = [plan.counts(b * evaluation_scale, evaluation_scale, scoring_scale)[0] for b in (2, 6.5, 10.99, 11)]
        assert direct == normalized[0].tolist()
