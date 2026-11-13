"""Generate standalone reference modules from the maintained author scaffold."""

from __future__ import annotations

from pathlib import Path

from .capabilities import capability_payload, list_capabilities, resolve_capabilities
from .scaffold import _imports, _literal, _runtime_wiring, _strategy_meta


def example_info(capability_id: str) -> dict:
    record = capability_payload(capability_id)
    kind = "executable_panel"
    requirements = "Base OHLCV panel; demonstration formulas are not a preferred investment method."
    if capability_id in {"point_in_time_data", "reference_series", "position_policy"}:
        kind = "schema_only"
        requirements = "Standard sessions cannot execute this declaration; a connected provider/engine is required."
    elif capability_id in {"index_timing", "board_timing", "board_membership"}:
        kind = "requires_market_inputs"
        requirements = "Supply the declared index history or board history/membership; identifiers are examples."
    elif capability_id == "research_contract":
        kind = "explicit_validation_metadata"
        requirements = "Only use when formal validation is explicitly requested; example periods are not evidence."
    elif capability_id == "extra_price_columns":
        requirements = "Requires actual amount values in CNY_thousand; missing values remain missing."
    dynamic = capability_id in {"portfolio_construction", "target_weight_decision"}
    return {
        "id": capability_id,
        "purpose": record["summary"],
        "kind": kind,
        "execution_shape": "panel_target_weight" if dynamic else "panel_signal",
        "required_inputs": requirements,
        "observe": (
            "Inspect declared configuration, actual targets, fills and account ledger."
            if dynamic
            else "Inspect declared configuration, aligned feature columns, raw intent and actual execution diagnostics."
        ),
        "limits": "Compile success alone does not establish data availability, execution support or investment performance.",
    }


def render_capability_example(capability_id: str, *, target_weight: bool = False) -> str:
    """Return a complete self-contained source; never import another strategy."""
    info = example_info(capability_id)
    dynamic = target_weight or info["execution_shape"] == "panel_target_weight"
    requested = ["target_weight_decision", capability_id] if dynamic else [capability_id]
    selected = set(resolve_capabilities("panel", requested))
    meta = _strategy_meta(f"example_{capability_id}", "rule", selected)
    meta["hypothesis"] = "Interface demonstration using causal historical change; choose formulas for the actual task."
    if capability_id == "extra_price_columns":
        meta["price_columns"] = ["amount"]
        meta["required_fields"][-1] = "amount"
    if capability_id == "typed_parameters":
        meta["strategy_parameter_specs"]["lookback"]["description"] = "Historical change window, in trading sessions."
    if capability_id == "index_timing":
        meta["index_code"] = "399006.SZ"
    if capability_id in {"board_timing", "board_membership"}:
        meta["board_index_codes"] = ["885001.TI"]
    if capability_id == "nav_risk":
        meta["risk_control"].update(nv_warn=0.95, nv_danger=0.9, nv_clear=0.8, nv_ratios=[1.0, 0.8, 0.5, 0.0])
    if capability_id == "drawdown_risk":
        meta["risk_control"].update(warn_dd=-0.1, danger_dd=-0.2, lock_dd=-0.3, dd_ratios=[1.0, 0.8, 0.5, 0.0])
    if capability_id == "cross_section":
        meta["cross_section_specs"] = [
            {
                "method": "rank",
                "source_col": "momentum",
                "output_col": "momentum_rank",
                "pct_col": "momentum_pct",
                "ascending": False,
                "sample": {"population": "eligible", "missing": "drop", "finite_only": True},
            }
        ]
    if capability_id == "point_in_time_data":
        meta["auxiliary_data_specs"][0].update(dataset="financial_reports", fields=["net_profit"])
    if capability_id == "reference_series":
        meta["reference_series_specs"][0].update(name="benchmark", symbol="399006.SZ")
    if capability_id == "position_policy":
        meta["position_policy"] = {
            "min_hold_days": 1,
            "max_hold_days": 20,
            "stop_loss_return": -0.1,
            "take_profit_return": 0.2,
            "trailing_drawdown": -0.1,
            "cooldown_after_exit_days": 2,
        }
    if capability_id == "research_contract":
        meta.update(
            universe_assumption={"source": "runtime", "notes": "Use the actual fixed task universe."},
            validation={"train_period": ["2024-01-02", "2024-06-28"], "test_period": ["2024-07-01", "2024-12-31"]},
            expected_market_regimes=["example_only"],
        )
    if dynamic:
        meta["portfolio_construction"].update(target_exposure=0.6, max_positions=3, eligibility_col="eligible")
        if capability_id == "portfolio_construction":
            meta["portfolio_construction"]["allocation_method"] = "equal_weight"
    source = (
        '"""REFERENCE_ONLY: '
        + info["purpose"]
        + "\n\n"
        + info["required_inputs"]
        + "\n"
        + info["observe"]
        + "\n"
        + info["limits"]
        + '\n"""\n\n'
        + "from __future__ import annotations\n\nimport numpy as np\n"
        + _imports("rule", selected)
        + "\n\n"
        + "REFERENCE_ONLY = True\nEXAMPLE_KIND = "
        + repr(info["kind"])
        + "\n"
        + "STRATEGY_META = "
        + _literal(meta)
        + "\n"
        + "STRATEGY_SEMANTICS = {'strategy_type': 'rule', 'market': 'A_share', 'timeframe': 'daily'}\n"
        + "STRATEGY_DESCRIPTION = {'purpose': "
        + repr(info["purpose"])
        + "}\n"
    )
    window = 'resolve_declared_parameters(STRATEGY_META)["lookback"]' if capability_id == "typed_parameters" else "5"
    source += """

def _compute_panel_features(df: pd.DataFrame) -> pd.DataFrame:
    # The full input is sorted by stock_code and trade_date; retain its exact index.
    out = df.loc[:, ["trade_date", "stock_code"]].copy()
    grouped = df.groupby("stock_code", sort=False)
    out["momentum"] = grouped["close"].pct_change(periods=WINDOW, fill_method=None)
    out["eligible"] = (np.isfinite(out["momentum"]) & (out["momentum"] > 0)).astype(bool)
""".replace("WINDOW", window)
    if capability_id == "extra_price_columns":
        source += """    amount = df["amount"].where(np.isfinite(df["amount"]) & (df["amount"] > 0))
    out["amount_cny"] = amount * 1000.0
    out["eligible"] &= out["amount_cny"].notna()
"""
    source += "    return out\n"
    if dynamic:
        if capability_id == "target_weight_decision" or target_weight:
            source += """

def build_target_weights(context):
    frame = context.market_slice
    candidates = frame.loc[frame["eligible"] & np.isfinite(frame["momentum"])].copy()
    candidates = candidates.sort_values(["momentum", "stock_code"], ascending=[False, True], kind="mergesort").head(3)
    if candidates.empty:
        return {}
    # Absolute fractions of total account equity, not normalized invested capital.
    return {str(code): 0.6 / len(candidates) for code in candidates["stock_code"]}
"""
    else:
        score = '1.0 - out["momentum_pct"]' if capability_id == "cross_section" else 'out["momentum"]'
        source += """

def _compute_panel_signals(df: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    out = df.copy(deep=False)
    out["candidate_priority"] = SCORE
    buy = out["eligible"] & np.isfinite(out["candidate_priority"])
    sell = (out["momentum"] < 0).fillna(False)
    return buy, sell, out
""".replace("SCORE", score)
    if capability_id in {"index_timing", "board_timing"}:
        hook = "build_index_timing_signal" if capability_id == "index_timing" else "build_board_timing_signal"
        source += f"""

def {hook}(frame: pd.DataFrame) -> pd.Series:
    ordered = frame.sort_values("trade_date", kind="mergesort")
    average = ordered["close"].rolling(20, min_periods=20).mean()
    return (ordered["close"] >= average).fillna(False).reindex(frame.index)
"""
    wiring = _runtime_wiring("rule", selected)
    if capability_id == "portfolio_construction":
        wiring = wiring.replace("    build_target_weights = staticmethod(build_target_weights)", "")
    return source + "\n\n" + wiring.rstrip() + "\n"


def public_capability_example(capability_id: str, request: dict) -> dict:
    info = example_info(capability_id)
    dynamic = request.get("portfolio_engine") == "target_weight"
    dynamic_risk = dynamic and capability_id in {"nav_risk", "drawdown_risk"}
    if dynamic_risk:
        info["execution_shape"] = "panel_target_weight"
    compatible = request.get("run_mode", "curve") != "single" and request.get("portfolio_engine") != "fixed_rebalance"
    compatible &= dynamic == (info["execution_shape"] == "panel_target_weight")
    return {
        **info,
        "full_example_matches_task_mode": bool(compatible),
        "source": render_capability_example(capability_id, target_weight=dynamic_risk),
    }


def write_capability_examples(directory: Path) -> None:
    """Regenerate maintained examples; no strategy production or backtest is run."""
    directory.mkdir(parents=True, exist_ok=True)
    for name in list_capabilities():
        (directory / f"{name}.py").write_text(render_capability_example(name), encoding="utf-8", newline="\n")
