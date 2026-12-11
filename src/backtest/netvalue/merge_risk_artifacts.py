"""Slot-risk ledgers and cost summaries attached during net-value merge."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from core.constants import COL_TRADE_DATE
from core.exceptions import DataValidationError
from core.frames.invariants import ensure_trade_date_normalized
from core.logging import log_info

from .merge_helpers import slot_initial_capital, strategy_fills_without_costs
from .result import PositionAccountingResult


@dataclass
class SlotBrokerArtifacts:
    orders: pd.DataFrame | None = None
    fills: pd.DataFrame | None = None
    risk_orders: pd.DataFrame | None = None
    risk_fills: pd.DataFrame | None = None
    rejections: pd.DataFrame | None = None
    risk_events: pd.DataFrame | None = None
    daily_by_slot: dict[str, pd.DataFrame] = field(default_factory=dict)
    no_cost_daily_by_slot: dict[str, pd.DataFrame] = field(default_factory=dict)
    actions: tuple[dict, ...] = ()
    actual_segments: pd.DataFrame | None = None


def _project_slot_trade_segments(result) -> pd.DataFrame:
    from backtest.evaluation.assess_broker_projection import build_assess_trades_from_broker_fills
    from backtest.evaluation.trade_segment_summary import empty_trade_segments_df

    segments = []
    for slot, marks in sorted(result.terminal_marks_by_slot.items(), key=lambda item: item[0].casefold()):
        strategy = result.strategy_fills_df
        strategy = strategy.loc[strategy["slot_id"].eq(slot)] if not strategy.empty else strategy
        risk = result.fills_df.loc[result.fills_df["slot_id"].eq(slot)]
        actions = tuple(event for event in result.corporate_actions if event["slot_id"] == slot)
        projected = build_assess_trades_from_broker_fills(
            strategy, risk_fills_df=risk, terminal_marks=marks, require_terminal_marks=True, corporate_actions=actions
        )
        if not projected.empty:
            segments.append(projected.assign(slot_id=slot))
    if not segments:
        return empty_trade_segments_df()
    return pd.concat(segments, ignore_index=True).sort_values(
        ["买入日", "stock_code", "卖出日", "slot_id"], kind="mergesort", ignore_index=True
    )


def build_slot_broker_artifacts(
    *,
    collect_ledger_artifacts: bool,
    build_risk_accounting: bool,
    cfg,
    spec,
    raw_processed: dict[str, pd.DataFrame],
    risk_processed: dict[str, pd.DataFrame],
    accounting_results: dict[str, PositionAccountingResult],
    quote_store,
    enforce_t1: bool,
) -> SlotBrokerArtifacts:
    if not collect_ledger_artifacts and not build_risk_accounting:
        return SlotBrokerArtifacts()
    from backtest.broker.slot_risk_fills import build_slot_broker_risk_fill_result

    from ..slot_broker import build_slot_broker_orders_and_fills, build_slot_broker_risk_orders
    from .cash_quotes import build_cash_quote_resolver

    slot_orders = {
        name: result.orders_df
        for name, result in accounting_results.items()
        if isinstance(result.orders_df, pd.DataFrame)
    }
    slot_fills = {
        name: result.fills_df
        for name, result in accounting_results.items()
        if isinstance(result.fills_df, pd.DataFrame)
    }
    if collect_ledger_artifacts:
        orders_df, fills_df = build_slot_broker_orders_and_fills(
            slot_orders=slot_orders,
            slot_fills=slot_fills,
            corporate_actions={
                name: result.corporate_actions
                for name, result in accounting_results.items()
                if result.corporate_actions
            },
        )
    else:
        orders_df, fills_df = None, None
    strategy_fills_for_risk = slot_fills
    if isinstance(fills_df, pd.DataFrame) and not fills_df.empty and "slot_id" in fills_df.columns:
        strategy_fills_for_risk = {
            str(slot_id): frame.reset_index(drop=True) for slot_id, frame in fills_df.groupby("slot_id", sort=False)
        }
    starting_order_index = len(fills_df) + 1 if isinstance(fills_df, pd.DataFrame) else 1
    quote_resolver = build_cash_quote_resolver(
        quote_store, require_pre_close=bool(getattr(cfg.trade_constraints, "require_pre_close", False))
    )
    common = {
        "raw_processed_dfs": raw_processed,
        "risk_processed_dfs": risk_processed,
        "initial_slot_capital": slot_initial_capital(cfg, spec=spec),
        "lot_size": max(int(getattr(cfg.portfolio, "lot_size", 1) or 1), 1),
        "allow_partial_fill": bool(getattr(cfg.portfolio, "allow_partial_fill", True)),
        "starting_order_index": starting_order_index,
        "trade_constraints": cfg.trade_constraints,
        "require_buy_eligibility": getattr(cfg, "require_buy_eligibility", False),
        "quote_resolver": quote_resolver,
        "corporate_actions": getattr(cfg, "corporate_actions", None),
        "enforce_t1": enforce_t1,
        "rebalance_on_reentry": build_risk_accounting and bool(getattr(cfg.portfolio, "rebalance_on_reentry", False)),
    }
    risk_result = build_slot_broker_risk_fill_result(
        strategy_fills_dfs=strategy_fills_for_risk,
        cost_cfg=cfg.transaction_cost,
        strategy_cost_cfg=cfg.transaction_cost,
        **common,
    )
    no_cost_daily: dict[str, pd.DataFrame] = {}
    if build_risk_accounting:
        no_cost_result = build_slot_broker_risk_fill_result(
            strategy_fills_dfs=strategy_fills_without_costs(strategy_fills_for_risk),
            cost_cfg=None,
            strategy_cost_cfg=None,
            **common,
        )
        no_cost_daily = no_cost_result.daily_accounting_by_slot
    artifacts = SlotBrokerArtifacts(
        daily_by_slot=risk_result.daily_accounting_by_slot,
        no_cost_daily_by_slot=no_cost_daily,
        actions=risk_result.corporate_actions,
        risk_events=risk_result.risk_events_df,
    )
    if not collect_ledger_artifacts:
        return artifacts
    if not isinstance(fills_df, pd.DataFrame):
        fills_df = pd.DataFrame()
    if not isinstance(orders_df, pd.DataFrame):
        orders_df = pd.DataFrame()
    if build_risk_accounting:
        from backtest.broker.risk_portfolio_overlay import project_strategy_orders

        fills_df = risk_result.strategy_fills_df
        orders_df = project_strategy_orders(orders_df, fills_df, risk_result.strategy_rejections_df)
        artifacts.actual_segments = _project_slot_trade_segments(risk_result)
    artifacts.orders = orders_df
    artifacts.fills = fills_df
    artifacts.risk_fills = risk_result.fills_df
    artifacts.risk_orders = build_slot_broker_risk_orders(artifacts.risk_fills)
    artifacts.rejections = risk_result.strategy_rejections_df
    return artifacts


def apply_slot_risk_accounting(
    processed: dict[str, pd.DataFrame],
    *,
    daily_accounting_by_slot: dict[str, pd.DataFrame],
    initial_slot_capital: float,
) -> None:
    risk_columns = (
        "risk_fill_count",
        "risk_buy_count",
        "risk_sell_count",
        "risk_commission",
        "risk_stamp_tax",
        "risk_slippage_cost",
        "risk_fee_cost",
        "risk_total_cost",
    )
    for slot_id, source in sorted(processed.items(), key=lambda item: str(item[0]).casefold()):
        accounting = daily_accounting_by_slot.get(slot_id)
        if not isinstance(accounting, pd.DataFrame) or accounting.empty:
            raise DataValidationError(f"{slot_id}: slot 风控影子账本缺失。")
        out = (
            ensure_trade_date_normalized(source.copy(), col=COL_TRADE_DATE)
            .sort_values(COL_TRADE_DATE, kind="mergesort")
            .reset_index(drop=True)
        )
        accounting = (
            ensure_trade_date_normalized(accounting.copy(), col=COL_TRADE_DATE)
            .sort_values(COL_TRADE_DATE, kind="mergesort")
            .reset_index(drop=True)
        )
        if len(out) != len(accounting) or not out[COL_TRADE_DATE].equals(accounting[COL_TRADE_DATE]):
            raise DataValidationError(f"{slot_id}: slot 风控影子账本日期与 processed frame 不一致。")
        for raw_name, source_name in {
            "cash_raw": "cash",
            "shares_raw": "shares",
            "position_value_abs_raw": "position_value_abs",
            "equity_raw": "equity",
        }.items():
            if raw_name not in out.columns and source_name in out.columns:
                out[raw_name] = out[source_name]
        out["net_value_risk_model"] = pd.to_numeric(out["net_value"], errors="raise")
        model_daily_return = (
            pd.to_numeric(out["daily_return"], errors="coerce").fillna(0.0)
            if "daily_return" in out.columns
            else out["net_value_risk_model"].pct_change().fillna(out["net_value_risk_model"] - 1.0)
        )
        out["daily_return_risk_model"] = model_daily_return
        out["equity_risk_model"] = out["net_value_risk_model"] * float(initial_slot_capital)
        for column in (
            "cash",
            "shares",
            "position_value_abs",
            "equity",
            "net_value",
            "daily_return",
            "utilization_rate",
        ):
            out[column] = pd.to_numeric(accounting[column], errors="raise").to_numpy(copy=False)
        if "cash_receivable" in out or "cash_receivable" in accounting:
            out["cash_receivable"] = (
                accounting.get("cash_receivable", pd.Series(0.0, index=accounting.index)).fillna(0.0).to_numpy()
            )
        for column in risk_columns + ("strategy_buy_count", "strategy_sell_count"):
            out[column] = pd.to_numeric(accounting[column], errors="raise").to_numpy(copy=False)
        if "cash_transfer" in accounting:
            out["cash_transfer_raw"] = out["cash_transfer"]
            out["cash_rebalanced_raw"] = out["cash_rebalanced"]
            out["cash_transfer"] = accounting["cash_transfer"].to_numpy(copy=False)
            out["cash_rebalanced"] = accounting["cash_rebalanced"].to_numpy(copy=False)
        out["buy_count"] = out["strategy_buy_count"] + out["risk_buy_count"]
        out["sell_count"] = out["strategy_sell_count"] + out["risk_sell_count"]
        for column, strategy_column, risk_column in (
            ("commission", "strategy_commission", "risk_commission"),
            ("stamp_tax", "strategy_stamp_tax", "risk_stamp_tax"),
            ("slippage_cost", "strategy_slippage_cost", "risk_slippage_cost"),
            ("total_cost", "strategy_fee_cost", "risk_fee_cost"),
        ):
            base = pd.to_numeric(accounting[strategy_column], errors="raise")
            out[strategy_column] = base
            out[column] = base + pd.to_numeric(out[risk_column], errors="raise")
        out["strategy_total_cost"] = pd.to_numeric(accounting["strategy_total_cost"], errors="raise")
        out["shares"] = pd.to_numeric(out["shares"], errors="raise").astype(int)
        out["position"] = (out["shares"] > 0).astype(int)
        out["position_value"] = out["position_value_abs"] / float(initial_slot_capital)
        out["accounting_utilization_rate"] = out["utilization_rate"]
        out["equity_final"] = out["net_value"]
        out["cash_equity"] = out["cash"] / float(initial_slot_capital)
        out["invested_equity"] = out["position_value_abs"] / float(initial_slot_capital)
        peak = out["net_value"].cummax()
        out["drawdown"] = out["net_value"] / peak - 1.0
        processed[slot_id] = out


def augment_cost_summary_with_risk(
    cost_df: pd.DataFrame | None,
    *,
    processed: dict[str, pd.DataFrame],
    no_cost_daily_by_slot: dict[str, pd.DataFrame],
    initial_slot_capital: float,
) -> pd.DataFrame | None:
    if not no_cost_daily_by_slot:
        return cost_df
    rows_by_slot: dict[str, dict[str, object]] = {}
    if isinstance(cost_df, pd.DataFrame) and not cost_df.empty:
        for _, row in cost_df.iterrows():
            rows_by_slot[str(row["portfolio"])] = row.to_dict()
    for slot_id, frame in sorted(processed.items(), key=lambda item: str(item[0]).casefold()):
        no_cost_daily = no_cost_daily_by_slot.get(slot_id)
        if not isinstance(no_cost_daily, pd.DataFrame) or no_cost_daily.empty:
            raise DataValidationError(f"{slot_id}: slot 无风险调仓成本对照账本缺失。")
        row = rows_by_slot.get(slot_id, {"portfolio": slot_id})
        for legacy_column in (
            "buy_cnt",
            "sell_cnt",
            "net_value_pre_cost",
            "net_value_post_cost",
            "cost_drag_pct",
            "cost_rate_sum",
        ):
            row[f"raw_strategy_{legacy_column}"] = row.get(legacy_column, np.nan)
        risk_pre = float(pd.to_numeric(no_cost_daily["net_value"], errors="raise").iloc[-1])
        risk_post = float(pd.to_numeric(frame["net_value"], errors="raise").iloc[-1])
        risk_total = float(pd.to_numeric(frame["risk_total_cost"], errors="coerce").fillna(0.0).sum())
        slippage_cost = float(pd.to_numeric(frame["slippage_cost"], errors="coerce").fillna(0.0).sum())
        fee_cost = float(pd.to_numeric(frame["total_cost"], errors="coerce").fillna(0.0).sum())
        for column in (
            "commission",
            "stamp_tax",
            "slippage_cost",
            "strategy_slippage_cost",
            "strategy_fee_cost",
            "strategy_total_cost",
        ):
            row[column] = float(pd.to_numeric(frame[column], errors="coerce").fillna(0.0).sum())
        row["buy_cnt"] = int(pd.to_numeric(frame["buy_count"], errors="coerce").fillna(0).sum())
        row["sell_cnt"] = int(pd.to_numeric(frame["sell_count"], errors="coerce").fillna(0).sum())
        row["risk_buy_cnt"] = int(pd.to_numeric(frame["risk_buy_count"], errors="coerce").fillna(0).sum())
        row["risk_sell_cnt"] = int(pd.to_numeric(frame["risk_sell_count"], errors="coerce").fillna(0).sum())
        for column in ("risk_commission", "risk_stamp_tax", "risk_slippage_cost", "risk_fee_cost", "risk_total_cost"):
            row[column] = float(pd.to_numeric(frame[column], errors="coerce").fillna(0.0).sum())
        row["risk_net_value_pre_cost"] = risk_pre
        row["risk_net_value_post_cost"] = risk_post
        row["risk_cost_drag_pct"] = (1.0 - risk_post / risk_pre) * 100.0 if risk_pre else np.nan
        row["risk_cost_rate_sum"] = risk_total / float(initial_slot_capital)
        row["net_value_pre_cost"] = risk_pre
        row["net_value_post_cost"] = risk_post
        row["cost_drag_pct"] = row["risk_cost_drag_pct"]
        row["fee_cost"] = fee_cost
        row["total_cost"] = fee_cost + slippage_cost
        row["cost_rate_sum"] = row["total_cost"] / float(initial_slot_capital)
        rows_by_slot[slot_id] = row
    if not rows_by_slot:
        return cost_df
    out = pd.DataFrame([rows_by_slot[key] for key in sorted(rows_by_slot, key=str.casefold)])
    preferred = [
        "portfolio",
        "raw_strategy_buy_cnt",
        "raw_strategy_sell_cnt",
        "buy_cnt",
        "sell_cnt",
        "risk_buy_cnt",
        "risk_sell_cnt",
        "net_value_pre_cost",
        "raw_strategy_net_value_pre_cost",
        "raw_strategy_net_value_post_cost",
        "risk_net_value_pre_cost",
        "net_value_post_cost",
        "cost_drag_pct",
        "raw_strategy_cost_drag_pct",
        "risk_cost_drag_pct",
        "cost_rate_sum",
        "raw_strategy_cost_rate_sum",
        "risk_cost_rate_sum",
        "commission",
        "stamp_tax",
        "slippage_cost",
        "fee_cost",
        "total_cost",
        "strategy_fee_cost",
        "strategy_slippage_cost",
        "strategy_total_cost",
        "risk_commission",
        "risk_stamp_tax",
        "risk_slippage_cost",
        "risk_fee_cost",
        "risk_total_cost",
    ]
    trailing = [column for column in out.columns if column not in preferred]
    return out.loc[:, [column for column in preferred if column in out.columns] + trailing]


def log_cost_summary(cost_df: pd.DataFrame | None, *, quiet: bool) -> None:
    if cost_df is None or cost_df.empty:
        return
    if not quiet:
        log_info("[COST_SUMMARY] per-portfolio trade counts and cost impact:")
        log_info(cost_df.to_string(index=False))
    total_buy = int(pd.to_numeric(cost_df["buy_cnt"], errors="coerce").fillna(0).sum())
    total_sell = int(pd.to_numeric(cost_df["sell_cnt"], errors="coerce").fillna(0).sum())
    avg_pre = float(pd.to_numeric(cost_df["net_value_pre_cost"], errors="coerce").mean())
    avg_post = float(pd.to_numeric(cost_df["net_value_post_cost"], errors="coerce").mean())
    total_drag = 1.0 - avg_post / avg_pre if np.isfinite(avg_pre) and avg_pre and np.isfinite(avg_post) else np.nan
    if not quiet:
        drag_pct = f"{total_drag * 100:.2f}%" if np.isfinite(total_drag) else "nan"
        log_info(
            f"[COST_SUMMARY] total_buy={total_buy} total_sell={total_sell} avg_pre_nv={avg_pre:.6f} avg_post_nv={avg_post:.6f} cost_drag={drag_pct}"
        )


__all__ = [
    "apply_slot_risk_accounting",
    "augment_cost_summary_with_risk",
    "build_slot_broker_artifacts",
    "log_cost_summary",
]
