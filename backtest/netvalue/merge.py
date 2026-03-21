"""
Net value merge and risk summary helpers.
"""
from __future__ import annotations

import os
from typing import Dict, Optional

import numpy as np
import pandas as pd

from core.constants import COL_TRADE_DATE, POSITION_UTILIZATION_THRESHOLD
from core.exceptions import DataValidationError
from core.global_store import MemoryStore, require_store
from core.logging_utils import log_info, log_warn
from core.pipeline_io import is_fast_pipeline, should_write_outputs

from ..evaluation.trade_segment_summary import (
    build_trade_segments_from_processed_dfs,
    build_trade_segments_summary_df,
)
from ..risk_control import apply_risk_control
from ..trade_calendar import normalize_trade_days_index
from .positions import add_position_and_returns_cash, add_position_and_returns_close_auto
from .result import NetValueMergeResult


def _slot_initial_capital(cfg, *, spec=None) -> float:
    if spec is None:
        raise DataValidationError("_slot_initial_capital 需要显式传入 spec。")
    slots = int(spec.portfolio_num_j) * int(spec.portfolio_num_i)
    total = float(getattr(cfg.portfolio, "initial_capital", 1.0) or 1.0)
    if slots <= 0:
        slots = 1
    return total / slots


def _summarize_risk_control(name: str, df: pd.DataFrame) -> dict:
    out = {"portfolio": name}
    if "risk_state" in df.columns:
        state_counts = df["risk_state"].value_counts(dropna=False).to_dict()
        for key, val in state_counts.items():
            out[f"risk_state_{key}"] = int(val)
    if "dd_state" in df.columns:
        dd_counts = df["dd_state"].value_counts(dropna=False).to_dict()
        for key, val in dd_counts.items():
            out[f"dd_state_{key}"] = int(val)
    if "drawdown" in df.columns:
        out["max_drawdown"] = float(pd.to_numeric(df["drawdown"], errors="coerce").min())
    if "utilization_rate" in df.columns:
        out["avg_utilization"] = float(pd.to_numeric(df["utilization_rate"], errors="coerce").mean())
    return out


def _build_risk_summary_df(processed: dict[str, pd.DataFrame]) -> pd.DataFrame | None:
    if not processed:
        return None
    rows = []
    for name, df in processed.items():
        if df is None or df.empty:
            continue
        rows.append(_summarize_risk_control(name, df))
    if not rows:
        return None
    return pd.DataFrame(rows)


def _store_or_write_risk_summary(
    summary_df: pd.DataFrame | None,
    *,
    store: MemoryStore,
    output_folder: str | None = None,
    cfg=None,
) -> None:
    if summary_df is None or summary_df.empty:
        return
    if cfg is None:
        raise DataValidationError("_write_risk_summary 需要显式传入 cfg。")
    fast_pipeline = is_fast_pipeline(cfg)
    if fast_pipeline:
        store = require_store(store, name="_write_risk_summary")
        store.portfolio.risk_control_summary_df = summary_df
        log_info(f"[RISK_SUMMARY] stored=memory rows={len(summary_df)}")
        return
    out_dir = output_folder or str(cfg.paths.net_value_unique_date)
    os.makedirs(out_dir, exist_ok=True)
    output_path = os.path.join(out_dir, "risk_control_summary.csv")
    summary_df.to_csv(output_path, index=False)
    log_info(f"[RISK_SUMMARY] stored={output_path} rows={len(summary_df)}")


def _build_risk_events(name: str, df: pd.DataFrame) -> list[dict]:
    if df is None or df.empty:
        return []
    if "trade_date" in df.columns:
        dates = pd.to_datetime(df["trade_date"], errors="raise").dt.normalize()
    else:
        dates = pd.Series(pd.to_datetime(df.index, errors="raise").normalize())
    util_col = None
    for col in ("effective_position_ratio", "utilization_rate", "final_position_ratio", "position"):
        if col in df.columns:
            util_col = col
            break
    if util_col is None:
        return []
    ratios = pd.to_numeric(df[util_col], errors="coerce").fillna(1.0).to_numpy(dtype="float64")
    active = ratios < POSITION_UTILIZATION_THRESHOLD
    if not active.any():
        return []

    risk_state = df["risk_state"].astype(str).to_numpy() if "risk_state" in df.columns else None
    dd_state = df["dd_state"].astype(str).to_numpy() if "dd_state" in df.columns else None
    drawdown = pd.to_numeric(df["drawdown"], errors="coerce").to_numpy() if "drawdown" in df.columns else None

    rows: list[dict] = []
    start_idx = None
    for i in range(len(active)):
        if active[i] and start_idx is None:
            start_idx = i
            continue
        if (not active[i]) and (start_idx is not None):
            end_idx = i - 1
            row = {
                "portfolio": name,
                "trigger_date": dates.iloc[start_idx],
                "end_date": dates.iloc[end_idx],
                "duration_days": int(end_idx - start_idx + 1),
                "recovery_date": dates.iloc[i],
            }
            if risk_state is not None:
                row["trigger_risk_state"] = risk_state[start_idx]
            if dd_state is not None:
                row["trigger_dd_state"] = dd_state[start_idx]
            if drawdown is not None:
                row["min_drawdown"] = float(np.nanmin(drawdown[start_idx : end_idx + 1]))
            rows.append(row)
            start_idx = None

    if start_idx is not None:
        end_idx = len(active) - 1
        row = {
            "portfolio": name,
            "trigger_date": dates.iloc[start_idx],
            "end_date": dates.iloc[end_idx],
            "duration_days": int(end_idx - start_idx + 1),
            "recovery_date": None,
        }
        if risk_state is not None:
            row["trigger_risk_state"] = risk_state[start_idx]
        if dd_state is not None:
            row["trigger_dd_state"] = dd_state[start_idx]
        if drawdown is not None:
            row["min_drawdown"] = float(np.nanmin(drawdown[start_idx : end_idx + 1]))
        rows.append(row)

    return rows


def _build_risk_events_df(processed: dict[str, pd.DataFrame]) -> pd.DataFrame | None:
    if not processed:
        return None
    rows: list[dict] = []
    for name, df in processed.items():
        rows.extend(_build_risk_events(name, df))
    if not rows:
        return None
    return pd.DataFrame(rows)


def _store_or_write_risk_events(
    events_df: pd.DataFrame | None,
    *,
    store: MemoryStore,
    output_folder: str | None = None,
    cfg=None,
) -> None:
    if events_df is None or events_df.empty:
        return
    if cfg is None:
        raise DataValidationError("_write_risk_events 需要显式传入 cfg。")
    fast_pipeline = is_fast_pipeline(cfg)
    if fast_pipeline:
        store = require_store(store, name="_write_risk_events")
        store.portfolio.risk_control_events_df = events_df
        log_info(f"[RISK_EVENTS] stored=memory rows={len(events_df)}")
        return
    out_dir = output_folder or str(cfg.paths.net_value_unique_date)
    os.makedirs(out_dir, exist_ok=True)
    output_path = os.path.join(out_dir, "risk_control_events.csv")
    events_df.to_csv(output_path, index=False)
    log_info(f"[RISK_EVENTS] stored={output_path} rows={len(events_df)}")


def _build_cost_summary_df(processed: dict[str, pd.DataFrame], *, cfg) -> pd.DataFrame | None:
    cost_rows = []
    for name, df in processed.items():
        summary = df.attrs.get("cost_summary")
        if not summary:
            continue
        row = {"portfolio": name}
        row.update(summary)
        cost_rows.append(row)
    if not cost_rows:
        return None
    cost_rows = sorted(cost_rows, key=lambda r: str(r["portfolio"]).casefold())
    cost_df = pd.DataFrame(cost_rows)
    cost_df["cost_drag_pct"] = pd.to_numeric(cost_df["cost_drag"], errors="coerce") * 100.0
    cols = [
        "portfolio",
        "buy_cnt",
        "sell_cnt",
        "net_value_pre_cost",
        "net_value_post_cost",
        "cost_drag_pct",
        "cost_rate_sum",
    ]
    return cost_df.loc[:, [c for c in cols if c in cost_df.columns]]


def merge_net_value_result_from_trading_dfs(
    trading_dfs: Dict[str, pd.DataFrame],
    *,
    store: MemoryStore,
    output_folder: Optional[str] = None,
    detail_output_folder: Optional[str] = None,
    trade_days: pd.DatetimeIndex | list[pd.Timestamp] | pd.DataFrame | None = None,
    execution_policy=None,
    ctx=None,
    cfg=None,
    spec=None,
    risk_cfg=None,
) -> NetValueMergeResult:
    cfg = cfg or getattr(ctx, "cfg", None)
    spec = spec or getattr(ctx, "spec", None)
    execution_policy = execution_policy or getattr(ctx, "execution_policy", None)
    if cfg is None or spec is None or execution_policy is None:
        raise DataValidationError(
            "merge_net_value_from_trading_dfs 需要显式传入 cfg/spec/execution_policy（或提供包含这些字段的 ctx）。"
        )
    if not trading_dfs:
        raise DataValidationError("trading_dfs 为空，无法合并净值。")

    fast_pipeline = is_fast_pipeline(cfg)
    write_outputs = should_write_outputs(cfg)
    store = require_store(store, name="merge_net_value_from_trading_dfs")
    risk_cfg = risk_cfg or getattr(ctx, "risk_cfg", None)
    if risk_cfg is None:
        raise DataValidationError(
            "merge_net_value_from_trading_dfs 需要显式 risk_cfg（参数或 ctx.risk_cfg）。"
        )
    write_file = write_outputs
    write_detail = write_outputs
    if detail_output_folder is None:
        detail_output_folder = str(cfg.paths.return_date_with_returns)
    if write_detail:
        os.makedirs(detail_output_folder, exist_ok=True)

    processed = {}
    processed_for_trade_segments = {}
    for name, df in trading_dfs.items():
        if df is None or df.empty:
            raise DataValidationError(f"{name}: trading_df 为空，无法计算净值。")
        if str(getattr(cfg.portfolio, "engine", "legacy")).lower() == "slot":
            processed_df = add_position_and_returns_cash(
                df,
                initial_capital=_slot_initial_capital(cfg, spec=spec),
                execution_policy=execution_policy,
                cfg=cfg,
            )
        else:
            processed_df = add_position_and_returns_close_auto(
                df,
                execution_policy=execution_policy,
                cfg=cfg,
            )
        processed_for_trade_segments[name] = processed_df
        cost_summary = processed_df.attrs.get("cost_summary")
        if risk_cfg.enabled:
            processed_df = apply_risk_control(
                processed_df,
                allow_intraday=bool(execution_policy.allow_intraday),
                execution_policy=execution_policy,
                enable_nv=risk_cfg.enable_nv,
                enable_dd=risk_cfg.enable_dd,
                warn_dd=risk_cfg.warn_dd,
                danger_dd=risk_cfg.danger_dd,
                lock_dd=risk_cfg.lock_dd,
                nv_warn=risk_cfg.nv_warn,
                nv_danger=risk_cfg.nv_danger,
                nv_clear=risk_cfg.nv_clear,
                nv_ratios=risk_cfg.nv_ratios,
                dd_ratios=risk_cfg.dd_ratios,
            )
            if cost_summary is not None:
                processed_df.attrs["cost_summary"] = cost_summary
        if write_detail:
            output_name = f"{name}_with_returns.csv"
            output_path = os.path.join(detail_output_folder, output_name)
            processed_df.to_csv(output_path, index=False)
        processed[name] = processed_df

    risk_summary_df = None
    risk_events_df = None
    if risk_cfg.enabled:
        risk_summary_df = _build_risk_summary_df(processed)
        risk_events_df = _build_risk_events_df(processed)
        _store_or_write_risk_summary(risk_summary_df, store=store, output_folder=output_folder, cfg=cfg)
        _store_or_write_risk_events(risk_events_df, store=store, output_folder=output_folder, cfg=cfg)

    trade_segments_df = build_trade_segments_from_processed_dfs(processed_for_trade_segments)
    trade_segments_summary_df = build_trade_segments_summary_df(trade_segments_df, prefix="实际交易段")
    store.portfolio.trade_segments_df = trade_segments_df
    store.portfolio.trade_segments_summary_df = trade_segments_summary_df
    if write_outputs:
        summary_dir = output_folder or str(cfg.paths.net_value_unique_date)
        os.makedirs(summary_dir, exist_ok=True)
        trade_segments_summary_df.to_csv(
            os.path.join(summary_dir, "trade_segments_summary.csv"),
            index=False,
            encoding="utf-8-sig",
        )

    # Reindex processed curves to full trade calendar for smooth net-value curves.
    if trade_days is None:
        raise DataValidationError("merge_net_value_from_trading_dfs 需要显式传入 trade_days。")
    trade_days_idx = normalize_trade_days_index(trade_days, name="trade_days")

    def _align_to_trade_calendar(df: pd.DataFrame, days_idx: pd.DatetimeIndex) -> pd.DataFrame:
        if df is None or df.empty or COL_TRADE_DATE not in df.columns:
            return df
        temp = df
        if not pd.api.types.is_datetime64_any_dtype(temp[COL_TRADE_DATE]):
            temp = df.copy()
            temp[COL_TRADE_DATE] = pd.to_datetime(temp[COL_TRADE_DATE], errors="raise").dt.normalize()
        if not temp[COL_TRADE_DATE].is_monotonic_increasing:
            temp = temp.sort_values(COL_TRADE_DATE, kind="mergesort").reset_index(drop=True)
        elif not isinstance(temp.index, pd.RangeIndex):
            temp = temp.reset_index(drop=True)
        if temp[COL_TRADE_DATE].duplicated().any():
            dup_cnt = int(temp[COL_TRADE_DATE].duplicated().sum())
            sample = temp.loc[temp[COL_TRADE_DATE].duplicated(), [COL_TRADE_DATE]].head(5).to_dict(orient="records")
            log_warn(f"交易日历对齐：发现 trade_date 重复 {dup_cnt}，已保留最后一条，sample={sample}")
            temp = temp.drop_duplicates(subset=[COL_TRADE_DATE], keep="last").reset_index(drop=True)
        temp = temp.set_index(COL_TRADE_DATE)
        temp = temp.reindex(days_idx)
        temp = temp.ffill()
        temp.index.name = COL_TRADE_DATE
        return temp.reset_index()

    if not processed:
        raise DataValidationError("processed 为空，无法合并净值。")

    for name, df in processed.items():
        if df is None or df.empty or COL_TRADE_DATE not in df.columns:
            continue
        series = df[COL_TRADE_DATE]
        if not pd.api.types.is_datetime64_any_dtype(series):
            series = pd.to_datetime(series, errors="raise").dt.normalize()
        if series.isna().any():
            raise DataValidationError(f"{name}: processed.trade_date 存在 NaT，无法对齐净值窗口。")
        processed_days_idx = pd.DatetimeIndex(sorted(series.unique()))
        missing_days = processed_days_idx.difference(trade_days_idx)
        if len(missing_days) > 0:
            sample = [pd.Timestamp(d).strftime("%Y-%m-%d") for d in missing_days[:5]]
            raise DataValidationError(f"{name}: processed.trade_date 存在不在 trade_days 中的日期：{sample}")

    aligned: dict[str, pd.DataFrame] = {}
    for name, df in processed.items():
        aligned[name] = _align_to_trade_calendar(df, trade_days_idx)
    merge_sources = aligned

    cost_df = _build_cost_summary_df(processed, cfg=cfg)
    if cost_df is not None and not cost_df.empty:
        store.portfolio.cost_summary_df = cost_df
        if not bool(cfg.run.quiet):
            log_info("[COST_SUMMARY] per-portfolio trade counts and cost impact:")
            log_info(cost_df.to_string(index=False))
        total_buy = int(pd.to_numeric(cost_df["buy_cnt"], errors="coerce").fillna(0).sum())
        total_sell = int(pd.to_numeric(cost_df["sell_cnt"], errors="coerce").fillna(0).sum())
        avg_pre = float(pd.to_numeric(cost_df["net_value_pre_cost"], errors="coerce").mean())
        avg_post = float(pd.to_numeric(cost_df["net_value_post_cost"], errors="coerce").mean())
        total_drag = np.nan
        if np.isfinite(avg_pre) and avg_pre:
            if np.isfinite(avg_post):
                total_drag = 1.0 - (avg_post / avg_pre)
        if not bool(cfg.run.quiet):
            drag_pct = f"{total_drag * 100:.2f}%" if np.isfinite(total_drag) else "nan"
            log_info(
                "[COST_SUMMARY] total_buy="
                f"{total_buy} total_sell={total_sell} avg_pre_nv={avg_pre:.6f} avg_post_nv={avg_post:.6f} cost_drag={drag_pct}"
            )

    store.portfolio.return_date_with_returns_dict.clear()
    store.portfolio.return_date_with_returns_dict.update(processed)

    dfs = []
    pos_frames = []
    for name, df in merge_sources.items():
        if df is None or df.empty:
            raise DataValidationError(f"{name}: processed df 为空。")
        if "trade_date" not in df.columns or "net_value" not in df.columns:
            raise DataValidationError(f"{name}: 缺少 trade_date/net_value 列，无法合并净值。")

        util_col = None
        for col in ("effective_position_ratio", "utilization_rate", "final_position_ratio", "position"):
            if col in df.columns:
                util_col = col
                break

        use_cols = ["trade_date", "net_value"]
        if util_col is not None and util_col not in use_cols:
            use_cols.append(util_col)

        temp = df.loc[:, use_cols].copy()
        temp["net_value"] = pd.to_numeric(temp["net_value"], errors="raise")
        temp = temp.set_index(COL_TRADE_DATE)
        if util_col is None:
            temp["utilization_rate"] = 0.0
        else:
            temp["utilization_rate"] = pd.to_numeric(temp[util_col], errors="coerce").fillna(0.0)
        temp["position_value"] = temp["net_value"] * temp["utilization_rate"]

        net_df = temp.loc[:, ["net_value"]].rename(columns={"net_value": f"{name}_with_returns_net_value"})
        pos_df = temp.loc[:, ["position_value"]].rename(columns={"position_value": f"{name}_position_value"})
        dfs.append(net_df)
        pos_frames.append(pos_df)

    if not dfs:
        raise DataValidationError("dfs 为空，无法合并净值。")

    merged = pd.concat(dfs, axis=1, sort=True).sort_index()
    value_cols = list(merged.columns)
    merged[value_cols] = merged[value_cols].ffill()
    # 槽位未激活期（仅前导 NaN）按净值=1.0 处理，避免 skipna 均值导致分母变化。
    merged[value_cols] = merged[value_cols].fillna(1.0)
    avg_net_value = merged[value_cols].mean(axis=1, skipna=False)
    merged["avg_net_value"] = avg_net_value
    merged["sum_net_value"] = avg_net_value

    if pos_frames:
        pos_df = pd.concat(pos_frames, axis=1, sort=True).sort_index()
        pos_cols = list(pos_df.columns)
        pos_df = pos_df.reindex(merged.index).ffill().fillna(0.0)
        sum_nv = merged[value_cols].sum(axis=1, skipna=False)
        sum_pos = pos_df[pos_cols].sum(axis=1, skipna=False)
        ratio = sum_pos / sum_nv.replace(0, np.nan)
        merged["utilization_rate"] = ratio.fillna(0.0).to_numpy()
        avg_position_value = (sum_pos / len(pos_cols)).to_numpy()
        merged["avg_position_value"] = avg_position_value
        merged["position_value"] = avg_position_value

    out = merged.reset_index().rename(columns={"index": "trade_date"})

    store.portfolio.merged_net_value_df = out

    if write_file:
        out_dir = output_folder or str(cfg.paths.net_value_unique_date)
        os.makedirs(out_dir, exist_ok=True)
        output_path = os.path.join(out_dir, "merged_net_value_with_sum.csv")
        out.to_csv(output_path, index=False)
        log_info(f"已成功保存合并文件到: {output_path}")
    elif fast_pipeline:
        log_info("已完成净值合并（fast_pipeline=1：输出写入内存 merged_net_value_df）")

    return NetValueMergeResult(
        merged_df=out,
        processed_dfs=dict(processed),
        trade_segments_df=trade_segments_df,
        trade_segments_summary_df=trade_segments_summary_df,
        risk_control_summary_df=risk_summary_df,
        risk_control_events_df=risk_events_df,
        cost_summary_df=cost_df,
    )


def merge_net_value_from_trading_dfs(
    trading_dfs: Dict[str, pd.DataFrame],
    *,
    store: MemoryStore,
    output_folder: Optional[str] = None,
    detail_output_folder: Optional[str] = None,
    trade_days: pd.DatetimeIndex | list[pd.Timestamp] | pd.DataFrame | None = None,
    execution_policy=None,
    ctx=None,
    cfg=None,
    spec=None,
    risk_cfg=None,
) -> pd.DataFrame:
    result = merge_net_value_result_from_trading_dfs(
        trading_dfs,
        store=store,
        output_folder=output_folder,
        detail_output_folder=detail_output_folder,
        trade_days=trade_days,
        execution_policy=execution_policy,
        ctx=ctx,
        cfg=cfg,
        spec=spec,
        risk_cfg=risk_cfg,
    )
    return result.merged_df


__all__ = ["merge_net_value_from_trading_dfs", "merge_net_value_result_from_trading_dfs"]
