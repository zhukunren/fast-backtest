"""Explicit simulator task supplied identically to new generators and judges."""

from __future__ import annotations

from copy import deepcopy


def execution_contract(original: dict) -> dict:
    contract = deepcopy(original)
    contract["terminal_policy"] = (
        "Account equity is marked to the last valid close without synthetic sale; the distinct cycle statistic uses residual acquisition COST as specified below."
    )
    contract["quantity_rules"] = {
        "300_and_301": "buy in multiples of 100 nominal units; a complete exit may sell the full remaining position",
        "688_and_689": "minimum buy 200 nominal units, then increments of one; configured lot_size=100 does not override this STAR rule",
        "primary_price_units": "normalized-price research quantities, not reconstructed corporate-action shares",
    }
    contract["fee_and_tick_rules"] = {
        "buy_price": "ceil(raw_open*(1+0.0005)/0.01)*0.01, with the engine's 1e-12 tick tolerance",
        "sell_price": "floor(raw_open*(1-0.0005)/0.01)*0.01, with the engine's 1e-12 tick tolerance",
        "commission_each_fill": "max(0.0003 * filled_qty * executed_price, 5 CNY)",
        "sell_tax_each_fill": "0.001 * filled_qty * executed_price; fixed experiment rate, not historical-tax reconstruction",
        "slippage_accounting": "already included in executed price; it is not debited a second time as a fee",
    }
    contract["sequential_allocation"] = {
        "start": "Initial cash CNY 1,000,000; no positions. Warmup bars compute features, not starting holdings.",
        "phase_order": "Process eligible next-opening sales before new opening entries; no same-day sale of newly bought shares under T+1 timing.",
        "priority": "Higher candidate_priority first; security code breaks equal-priority ties.",
        "initial_budget": "B = min(0.95*C, max(E-V,0)), using cash C, equity E and invested value V at the entry phase after opening sales.",
        "weight": "w=1/min(remaining_position_slots, remaining_candidates); skip already-held or unavailable quotes and recompute weights as entries are processed.",
        "request": "Normalize floor(min(B*w, max(0.5*E-existing_position_value,0))/raw_open) using the security's quantity rule.",
        "affordability": "The broker caps actual debit including fees/slippage at min(B, remaining_single_position_allowance); partial filling is allowed. Decrement B by actual cash debit after each fill.",
        "buffer_meaning": "5% of entry-phase CASH, not necessarily 5% of total equity; equal weights need not produce equal filled positions.",
    }
    contract["tradability"] = {
        "required_quotes": "A valid next bar/open and finite positive quote are required. Missing quotes or nonpositive daily volume cannot produce a fill.",
        "volume_participation": "disabled; no use of a fraction of full-day volume for order sizing",
        "price_limits": "Frozen engine safeguards use +/-19.8% for this 300/301/688 universe, rounded to CNY0.01 against previous observed close; limit-up buys and limit-down sells are blocked. This is an engine convention, not a claim of exact statutory exchange limits.",
        "missing_holding_quote": "Existing positions use the last valid account mark for valuation; absence does not create a tradable quote.",
        "risk_overlay": "No strategy-level NAV/drawdown risk overlay and no index/board timing providers.",
    }
    contract["portfolio_metrics"] = {
        "R": "Final marked account equity / initial capital - 1, including actual paid fees and executed-price slippage.",
        "D": "Maximum nonnegative peak-to-trough loss fraction of the account equity series.",
        "joint": "Valid program AND observed R>=0 AND D<=0.30 AND W>=0.50. This is an engine-defined historical label, not an investment validation.",
    }
    contract["cycle_win_rate_W"] = {
        "cycle": "For each security, start when holdings increase from zero; add all purchase cash including buy fees; accumulate net proceeds from partial sales; close the cycle only when holdings return to zero.",
        "fully_closed_return": "(all net sale proceeds)/(all purchase cash including fees)-1",
        "residual_basis": "Track the cost cash of the remaining quantity at average acquisition cash cost; partial sells reduce this residual basis proportionately.",
        "unclosed_return": "(realized net sale proceeds + remaining acquisition COST CASH)/(all purchase cash)-1. Do NOT substitute the current market value in this statistic.",
        "unsold_cycle": "Exactly zero cycle return when nothing has been sold, even if account equity has an unrealized gain or loss.",
        "partial_exit_cycle": "Can have a nonzero projected return because realized sale proceeds are retained.",
        "win": "Strictly positive reported cycle return; zero is not a win. W = winning cycles / all reported cycles (closed plus residual cost-projected cycles). Zero cycles means W=0.",
        "residual_end_date": "The reporting path labels a residual cycle with its last fill date, not necessarily the final account date; no sale fill is synthesized.",
        "no_signals": "The no-entry path omits numeric R/D and the account curve, reports zero cycles and W=0, and is not a qualification. Do not fill its missing return with zero for prediction/evaluation.",
    }
    contract["activity_sensitivity"] = {
        "minimum_reported_cycles": 12,
        "primary_unchanged": True,
        "prediction_instruction": "Requested probability_joint_target concerns the PRIMARY joint label without the 12-cycle condition. The stronger label is a prespecified analysis sensitivity, not a hidden primary requirement.",
    }
    contract["worked_examples"] = [
        {
            "case": "unsold gain",
            "buy_cash": 2000,
            "remaining_market_value": 3000,
            "sale_cash": 0,
            "cycle_return_for_W": 0,
            "cycle_is_win": False,
        },
        {
            "case": "partial realized sale",
            "buy_cash": 2000,
            "sale_cash": 1200,
            "remaining_cost_cash": 1000,
            "remaining_market_value": 1500,
            "cycle_return_for_W": 0.10,
            "hypothetical_market_mark_return_not_used_for_W": 0.35,
        },
        {
            "case": "two-slot example",
            "initial_cash": 10000,
            "quotes": 10,
            "filled_qty_each": 400,
            "executed_buy_price": 10.01,
            "commission_each": 5,
            "remaining_cash": 1982,
            "terminal_marks": [12, 9],
            "account_equity": 10382,
            "reported_cycle_returns": [0, 0],
            "W": 0,
            "qualifies": False,
        },
    ]
    contract["data_units"] = {
        "volume": "source vendor hands divided by the normalization factor ratio; not converted to shares",
        "OHLC": "raw CNY prices multiplied by factor_t / first observed factor in 2021",
        "pre_close": "previous observed close in the same price representation",
        "membership": "fixed contemporary 64-security list, not PIT; no hidden financial-result feedback or future-period claim",
    }
    return contract
