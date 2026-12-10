"""Deterministic summary, calendar, and source-frame helpers for net-value merge."""

from __future__ import annotations

import numpy as np
import pandas as pd

from core.constants import COL_TRADE_DATE, POSITION_UTILIZATION_THRESHOLD
from core.exceptions import DataValidationError
from core.frames.invariants import ensure_trade_date_normalized
from core.logging import log_warn

from .result import PositionAccountingResult

_UTILIZATION_COL_CANDIDATES = (
    "accounting_utilization_rate",
    "effective_position_ratio",
    "utilization_rate",
    "final_position_ratio",
    "position",
)


def slot_initial_capital(cfg, *, spec=None) -> float:
    if spec is None:
        raise DataValidationError("_slot_initial_capital 需要显式传入 spec。")
    slots = int(spec.portfolio_num_j) * int(spec.portfolio_num_i)
    total = float(getattr(cfg.portfolio, "initial_capital", 1.0) or 1.0)
    return total / max(slots, 1)


def summarize_risk_control(name: str, df: pd.DataFrame) -> dict:
    out = {"portfolio": name}
    for column, prefix in (("risk_state", "risk_state_"), ("dd_state", "dd_state_")):
        if column in df.columns:
            for key, value in df[column].value_counts(dropna=False).to_dict().items():
                out[f"{prefix}{key}"] = int(value)
    if "drawdown" in df.columns:
        out["max_drawdown"] = float(pd.to_numeric(df["drawdown"], errors="coerce").min())
    if "utilization_rate" in df.columns:
        out["avg_utilization"] = float(pd.to_numeric(df["utilization_rate"], errors="coerce").mean())
    return out


def build_risk_summary_df(processed: dict[str, pd.DataFrame]) -> pd.DataFrame | None:
    rows = [
        summarize_risk_control(name, df)
        for name, df in processed.items()
        if isinstance(df, pd.DataFrame) and not df.empty
    ]
    return pd.DataFrame(rows) if rows else None


def build_risk_events(name: str, df: pd.DataFrame) -> list[dict]:
    if df is None or df.empty:
        return []
    dates = (
        ensure_trade_date_normalized(df, col="trade_date")["trade_date"]
        if "trade_date" in df.columns
        else pd.Series(pd.to_datetime(df.index, errors="raise").normalize())
    )
    util_col = next(
        (
            column
            for column in ("effective_position_ratio", "utilization_rate", "final_position_ratio", "position")
            if column in df.columns
        ),
        None,
    )
    if util_col is None:
        return []
    active = (
        pd.to_numeric(df[util_col], errors="coerce").fillna(1.0).to_numpy(dtype="float64")
        < POSITION_UTILIZATION_THRESHOLD
    )
    if not active.any():
        return []
    risk_state = df["risk_state"].astype(str).to_numpy() if "risk_state" in df.columns else None
    dd_state = df["dd_state"].astype(str).to_numpy() if "dd_state" in df.columns else None
    drawdown = pd.to_numeric(df["drawdown"], errors="coerce").to_numpy() if "drawdown" in df.columns else None
    rows: list[dict] = []
    start_idx = None
    for index in range(len(active) + 1):
        is_end = index == len(active) or not active[index]
        if not is_end and start_idx is None:
            start_idx = index
            continue
        if start_idx is None or not is_end:
            continue
        end_idx = index - 1
        row = {
            "portfolio": name,
            "trigger_date": dates.iloc[start_idx],
            "end_date": dates.iloc[end_idx],
            "duration_days": int(end_idx - start_idx + 1),
            "recovery_date": dates.iloc[index] if index < len(active) else None,
        }
        if risk_state is not None:
            row["trigger_risk_state"] = risk_state[start_idx]
        if dd_state is not None:
            row["trigger_dd_state"] = dd_state[start_idx]
        if drawdown is not None:
            row["min_drawdown"] = float(np.nanmin(drawdown[start_idx : end_idx + 1]))
        rows.append(row)
        start_idx = None
    return rows


def build_risk_events_df(processed: dict[str, pd.DataFrame]) -> pd.DataFrame | None:
    rows: list[dict] = []
    for name, df in processed.items():
        rows.extend(build_risk_events(name, df))
    return pd.DataFrame(rows) if rows else None


def build_cost_summary_df(accounting_results: dict[str, PositionAccountingResult]) -> pd.DataFrame | None:
    rows = []
    for name, result in accounting_results.items():
        if result.cost_summary:
            row = {"portfolio": name}
            row.update(result.cost_summary)
            rows.append(row)
    if not rows:
        return None
    cost_df = pd.DataFrame(sorted(rows, key=lambda row: str(row["portfolio"]).casefold()))
    cost_df["cost_drag_pct"] = pd.to_numeric(cost_df["cost_drag"], errors="coerce") * 100.0
    columns = [
        "portfolio",
        "buy_cnt",
        "sell_cnt",
        "net_value_pre_cost",
        "net_value_post_cost",
        "cost_drag_pct",
        "cost_rate_sum",
    ]
    return cost_df.loc[:, [column for column in columns if column in cost_df.columns]]


def resolve_utilization_col(df: pd.DataFrame) -> str | None:
    return next((column for column in _UTILIZATION_COL_CANDIDATES if column in df.columns), None)


def prepare_merge_source_frame(name: str, df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    if df is None or df.empty:
        raise DataValidationError(f"{name}: processed df 为空。")
    if COL_TRADE_DATE not in df.columns or "net_value" not in df.columns:
        raise DataValidationError(f"{name}: 缺少 trade_date/net_value 列，无法合并净值。")
    util_col = resolve_utilization_col(df)
    use_cols = [COL_TRADE_DATE, "net_value"] + ([util_col] if util_col is not None else [])
    temp = df.loc[:, use_cols].copy()
    temp.attrs = {}
    temp = ensure_trade_date_normalized(temp, col=COL_TRADE_DATE)
    temp["net_value"] = pd.to_numeric(temp["net_value"], errors="raise").ffill().fillna(1.0)
    temp["utilization_rate"] = pd.to_numeric(temp[util_col], errors="coerce").fillna(0.0) if util_col else 0.0
    temp["position_value"] = temp["net_value"] * temp["utilization_rate"]
    temp = temp.set_index(COL_TRADE_DATE)
    net_df = temp.loc[:, ["net_value"]].rename(columns={"net_value": f"{name}_with_returns_net_value"})
    pos_df = temp.loc[:, ["position_value"]].rename(columns={"position_value": f"{name}_position_value"})
    net_df.attrs = {}
    pos_df.attrs = {}
    return temp, net_df, pos_df


def build_single_merged_df(name: str, df: pd.DataFrame) -> pd.DataFrame:
    temp, net_df, _ = prepare_merge_source_frame(name, df)
    net_col = str(net_df.columns[0])
    out = net_df.copy()
    utilization = temp["utilization_rate"].to_numpy(dtype="float64", copy=False)
    position_value = temp["position_value"].to_numpy(dtype="float64", copy=False)
    out["avg_net_value"] = out[net_col].to_numpy(dtype="float64", copy=False)
    out["sum_net_value"] = out[net_col].to_numpy(dtype="float64", copy=False)
    out["utilization_rate"] = utilization
    out["avg_position_value"] = position_value
    out["position_value"] = position_value
    return out.reset_index()


def align_to_trade_calendar(df: pd.DataFrame, days_idx: pd.DatetimeIndex) -> pd.DataFrame:
    if df is None or df.empty or COL_TRADE_DATE not in df.columns:
        return df
    temp = ensure_trade_date_normalized(df, col=COL_TRADE_DATE)
    if not temp[COL_TRADE_DATE].is_monotonic_increasing:
        temp = temp.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
    elif not isinstance(temp.index, pd.RangeIndex):
        temp = temp.reset_index(drop=True)
    if temp[COL_TRADE_DATE].duplicated().any():
        duplicate_count = int(temp[COL_TRADE_DATE].duplicated().sum())
        sample = temp.loc[temp[COL_TRADE_DATE].duplicated(), [COL_TRADE_DATE]].head(5).to_dict(orient="records")
        log_warn(f"交易日历对齐：发现 trade_date 重复 {duplicate_count}，已保留最后一条，sample={sample}")
        temp = temp.drop_duplicates(subset=[COL_TRADE_DATE], keep="last").reset_index(drop=True)
    temp = temp.set_index(COL_TRADE_DATE).reindex(days_idx).ffill()
    temp.index.name = COL_TRADE_DATE
    return temp.reset_index()


def align_slot_curve(df: pd.DataFrame, days_idx: pd.DatetimeIndex) -> pd.DataFrame:
    """Align only the published curve inputs, leaving account details in their original frame."""
    columns = [name for name in (COL_TRADE_DATE, "net_value", resolve_utilization_col(df)) if name in df.columns]
    return align_to_trade_calendar(df.loc[:, columns], days_idx)


def validate_processed_dates(processed: dict[str, pd.DataFrame], *, trade_days_idx: pd.DatetimeIndex) -> None:
    for name, df in processed.items():
        if df is None or df.empty or COL_TRADE_DATE not in df.columns:
            continue
        normalized = ensure_trade_date_normalized(df, col=COL_TRADE_DATE)
        series = normalized[COL_TRADE_DATE]
        if series.isna().any():
            raise DataValidationError(f"{name}: processed.trade_date 存在 NaT，无法对齐净值窗口。")
        missing_days = pd.DatetimeIndex(sorted(series.unique())).difference(trade_days_idx)
        if len(missing_days) > 0:
            sample = [pd.Timestamp(day).strftime("%Y-%m-%d") for day in missing_days[:5]]
            raise DataValidationError(f"{name}: processed.trade_date 存在不在 trade_days 中的日期：{sample}")


def strategy_fills_without_costs(slot_fills: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    no_cost: dict[str, pd.DataFrame] = {}
    for slot_id, frame in sorted(slot_fills.items(), key=lambda item: str(item[0]).casefold()):
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            no_cost[slot_id] = pd.DataFrame()
            continue
        out = frame.copy()
        qty = pd.to_numeric(out["qty"], errors="raise").astype(int)
        exec_price = pd.to_numeric(out["price"], errors="raise")
        slippage_cost = (
            pd.to_numeric(out["slippage_cost"], errors="coerce").fillna(0.0)
            if "slippage_cost" in out.columns
            else pd.Series(0.0, index=out.index, dtype="float64")
        )
        per_share_slippage = slippage_cost / qty.where(qty > 0, 1)
        side = out["side"].astype(str).str.strip().str.lower()
        raw_price = exec_price.copy()
        raw_price.loc[side.eq("buy")] -= per_share_slippage.loc[side.eq("buy")]
        raw_price.loc[side.eq("sell")] += per_share_slippage.loc[side.eq("sell")]
        notional = qty * raw_price
        out["price"] = raw_price
        for column in ("commission", "stamp_tax", "slippage_cost", "total_cost"):
            out[column] = 0.0
        out["cash_delta"] = 0.0
        out.loc[side.eq("buy"), "cash_delta"] = -notional.loc[side.eq("buy")]
        out.loc[side.eq("sell"), "cash_delta"] = notional.loc[side.eq("sell")]
        no_cost[slot_id] = out
    return no_cost


def merge_multiple_sources(merge_sources: dict[str, pd.DataFrame]) -> pd.DataFrame:
    net_frames: list[pd.DataFrame] = []
    position_frames: list[pd.DataFrame] = []
    for name, df in merge_sources.items():
        _temp, net_df, position_df = prepare_merge_source_frame(name, df)
        net_frames.append(net_df)
        position_frames.append(position_df)
    if not net_frames:
        raise DataValidationError("dfs 为空，无法合并净值。")
    merged = pd.concat(net_frames, axis=1, sort=True).sort_index()
    value_cols = list(merged.columns)
    merged[value_cols] = merged[value_cols].ffill().fillna(1.0)
    avg_net_value = merged[value_cols].mean(axis=1, skipna=False)
    merged["avg_net_value"] = avg_net_value
    merged["sum_net_value"] = avg_net_value
    if position_frames:
        position_df = pd.concat(position_frames, axis=1, sort=True).sort_index()
        position_cols = list(position_df.columns)
        position_df = position_df.reindex(merged.index).ffill().fillna(0.0)
        sum_net_value = merged[value_cols].sum(axis=1, skipna=False)
        sum_position = position_df[position_cols].sum(axis=1, skipna=False)
        merged["utilization_rate"] = (sum_position / sum_net_value.replace(0, np.nan)).fillna(0.0).to_numpy()
        avg_position_value = (sum_position / len(position_cols)).to_numpy()
        merged["avg_position_value"] = avg_position_value
        merged["position_value"] = avg_position_value
    return merged.reset_index().rename(columns={"index": "trade_date"})


__all__ = [
    "align_to_trade_calendar",
    "build_cost_summary_df",
    "build_risk_events_df",
    "build_risk_summary_df",
    "build_single_merged_df",
    "merge_multiple_sources",
    "prepare_merge_source_frame",
    "resolve_utilization_col",
    "slot_initial_capital",
    "strategy_fills_without_costs",
    "summarize_risk_control",
    "validate_processed_dates",
]
