"""
Export backtest artifacts to web-readable JSON files.

Usage after a backtest run:
    from web.exporter import export_run
    export_run(run_id, run_result=result)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from backtest.results import PortfolioArtifacts, PortfolioRunResult


def _web_data_dir(run_id: str) -> Path:
    return Path(__file__).resolve().parent / "data" / run_id


def _safe_float(v: Any) -> float:
    try:
        f = float(v)
        if pd.isna(f):
            return 0.0
        return f
    except Exception:
        return 0.0


def _df_to_json_safe(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Convert DataFrame to JSON-safe list of dicts."""
    records = []
    for _, row in df.iterrows():
        rec = {}
        for col in df.columns:
            val = row[col]
            if pd.isna(val):
                rec[col] = None
            elif isinstance(val, (pd.Timestamp,)):
                rec[col] = val.strftime("%Y-%m-%d")
            elif hasattr(val, "item"):
                rec[col] = val.item()
            else:
                rec[col] = val
        records.append(rec)
    return records


def require_explicit_artifacts(
    *,
    artifacts: PortfolioArtifacts | None = None,
    run_result: PortfolioRunResult | None = None,
) -> PortfolioArtifacts:
    error_msg = "需要显式 PortfolioArtifacts：请传入 artifacts，或传入带 artifacts 的 run_result。"
    if isinstance(artifacts, PortfolioArtifacts):
        return artifacts
    if isinstance(run_result, PortfolioRunResult):
        try:
            return run_result.require_artifacts()
        except ValueError as exc:
            raise ValueError(error_msg) from exc
    raise ValueError(error_msg)


def build_net_value_payload(artifacts: PortfolioArtifacts) -> dict[str, Any] | None:
    df = artifacts.merged_df
    if not isinstance(df, pd.DataFrame) or df.empty or "trade_date" not in df.columns:
        return None

    df = df.copy()
    df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.strftime("%Y-%m-%d")
    data: dict[str, Any] = {"dates": df["trade_date"].tolist()}

    if "sum_net_value" in df.columns:
        nv = pd.to_numeric(df["sum_net_value"], errors="coerce").fillna(1.0)
        data["net_value"] = [round(_safe_float(v), 6) for v in nv]
        peak = nv.cummax()
        dd = (nv - peak) / peak
        data["drawdown"] = [round(_safe_float(v), 6) for v in dd]

    if "utilization_rate" in df.columns:
        util = pd.to_numeric(df["utilization_rate"], errors="coerce").fillna(0.0)
        data["utilization"] = [round(_safe_float(v), 4) for v in util]

    nv_cols = [
        c for c in df.columns
        if c.endswith("_net_value") and c not in ("sum_net_value", "avg_net_value")
    ]
    if nv_cols:
        data["portfolios"] = {}
        for col in nv_cols:
            name = col.replace("_with_returns_net_value", "")
            vals = pd.to_numeric(df[col], errors="coerce").fillna(1.0)
            data["portfolios"][name] = [round(_safe_float(v), 6) for v in vals]
    return data


def build_trades_payload(artifacts: PortfolioArtifacts) -> dict[str, Any] | None:
    df = artifacts.trade_segments_df_or_none()
    if not isinstance(df, pd.DataFrame) or df.empty:
        df = artifacts.trade_segments_summary_df_or_none()
    if not isinstance(df, pd.DataFrame) or df.empty:
        return None
    return {
        "columns": list(df.columns),
        "records": _df_to_json_safe(df),
    }


def build_positions_payload(artifacts: PortfolioArtifacts) -> list[dict[str, Any]]:
    rwr = artifacts.return_date_with_returns_dict_or_none()
    if not isinstance(rwr, dict) or not rwr:
        return []

    result: list[dict[str, Any]] = []
    for name, df in sorted(rwr.items(), key=lambda x: str(x[0]).casefold()):
        if not isinstance(df, pd.DataFrame) or df.empty:
            continue
        keep_cols = []
        for col in (
            "trade_date", "stock_code", "direction", "open", "close",
            "net_value", "position", "buy_trade", "sell_trade",
            "return_pct", "utilization_rate", "effective_position_ratio",
        ):
            if col in df.columns:
                keep_cols.append(col)
        if not keep_cols:
            continue
        sub = df[keep_cols].copy()
        if "trade_date" in sub.columns:
            sub["trade_date"] = pd.to_datetime(sub["trade_date"]).dt.strftime("%Y-%m-%d")
        result.append({"name": name, "records": _df_to_json_safe(sub)})
    return result


def build_daily_holdings_payload(artifacts: PortfolioArtifacts) -> dict[str, list[dict[str, Any]]] | None:
    rwr = artifacts.return_date_with_returns_dict_or_none()
    if not isinstance(rwr, dict) or not rwr:
        return None

    frames = []
    for slot_name, df in sorted(rwr.items(), key=lambda x: str(x[0]).casefold()):
        if not isinstance(df, pd.DataFrame) or df.empty:
            continue
        slot_label = slot_name.replace("df_", "").replace("_with_returns", "").replace("_", "-")
        if "trade_date" not in df.columns or "stock_code" not in df.columns:
            continue
        keep_cols = [
            col for col in ("trade_date", "stock_code", "direction", "close", "net_value")
            if col in df.columns
        ]
        sub = df[keep_cols].copy()
        if "direction" not in sub.columns:
            sub["direction"] = ""
        if "close" not in sub.columns:
            sub["close"] = None
        if "net_value" not in sub.columns:
            sub["net_value"] = None
        sub = sub[["trade_date", "stock_code", "direction", "close", "net_value"]]
        sub["slot"] = slot_label
        frames.append(sub)

    if not frames:
        return None

    all_df = pd.concat(frames, ignore_index=True)
    all_df = all_df.dropna(subset=["stock_code"])
    all_df = all_df[all_df["stock_code"] != ""]
    if all_df.empty:
        return None

    all_df["trade_date"] = pd.to_datetime(all_df["trade_date"], errors="coerce")
    all_df = all_df.dropna(subset=["trade_date"])
    if all_df.empty:
        return None
    all_df = all_df.sort_values(["trade_date", "slot"], kind="mergesort").reset_index(drop=True)
    all_df["trade_date"] = all_df["trade_date"].dt.strftime("%Y-%m-%d")
    all_df["direction"] = all_df["direction"].fillna("")
    all_df["close"] = pd.to_numeric(all_df["close"], errors="coerce").round(2)
    all_df["net_value"] = pd.to_numeric(all_df["net_value"], errors="coerce").round(4)

    by_date: dict[str, list[dict[str, Any]]] = {}
    for date_str, group in all_df.groupby("trade_date", sort=True):
        holdings = []
        for _, row in group.iterrows():
            holdings.append(
                {
                    "slot": row["slot"],
                    "code": str(row["stock_code"]),
                    "dir": str(row["direction"]),
                    "close": None if pd.isna(row["close"]) else float(row["close"]),
                    "nv": None if pd.isna(row["net_value"]) else float(row["net_value"]),
                }
            )
        by_date[str(date_str)] = holdings
    return by_date or None


def _write_json_if_present(path: Path, payload: Any) -> None:
    if payload is None:
        return
    if isinstance(payload, list) and not payload:
        return
    if isinstance(payload, dict) and not payload:
        return
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def export_run(
    run_id: str,
    *,
    artifacts: PortfolioArtifacts | None = None,
    run_result: PortfolioRunResult | None = None,
) -> Path:
    """
    Export run artifacts to web/data/{run_id}/ as JSON files.

    Returns the export directory path.
    """
    out_dir = _web_data_dir(run_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    resolved_artifacts = require_explicit_artifacts(
        artifacts=artifacts,
        run_result=run_result,
    )

    _export_net_value(resolved_artifacts, out_dir)
    _export_trades(resolved_artifacts, out_dir)
    _export_positions(resolved_artifacts, out_dir)

    return out_dir


def _export_net_value(artifacts: PortfolioArtifacts, out_dir: Path) -> None:
    """Export merged net value curve."""
    _write_json_if_present(out_dir / "net_value.json", build_net_value_payload(artifacts))


def _export_trades(artifacts: PortfolioArtifacts, out_dir: Path) -> None:
    """Export trade segment summary."""
    _write_json_if_present(out_dir / "trades.json", build_trades_payload(artifacts))


def _export_positions(artifacts: PortfolioArtifacts, out_dir: Path) -> None:
    """Export per-portfolio position details."""
    _write_json_if_present(out_dir / "positions.json", build_positions_payload(artifacts))


__all__ = [
    "build_daily_holdings_payload",
    "build_net_value_payload",
    "build_positions_payload",
    "build_trades_payload",
    "export_run",
    "require_explicit_artifacts",
]
