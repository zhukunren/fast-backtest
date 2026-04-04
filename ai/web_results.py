"""
Web job result payload and output file helpers.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import pandas as pd

from .web_models import JobRecord
from .web_utils import compute_overview_from_summary


def register_job_file(job: JobRecord, name: str, path: Path) -> None:
    job.files[name] = Path(path)


def _sorted_job_file_names(job: JobRecord) -> list[str]:
    return sorted(job.files.keys(), key=str.casefold)


def assemble_results_payload(
    job: JobRecord,
    merged_df: Optional[pd.DataFrame],
    summary_df: Optional[pd.DataFrame],
    metrics: Optional[dict],
) -> dict:
    files = {
        name: f"/api/jobs/{job.job_id}/download/{name}"
        for name in _sorted_job_file_names(job)
    }
    result: dict = {
        "ok": True,
        "job_id": job.job_id,
        "files": files,
    }

    if summary_df is not None and not summary_df.empty:
        result["backtest_summary"] = summary_df.to_dict(orient="records")
        result["overview"] = compute_overview_from_summary(summary_df)

    if merged_df is not None and not merged_df.empty:
        df = merged_df.copy()
        if "trade_date" in df.columns:
            df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce")
            df = df.dropna(subset=["trade_date"])
            df = df.sort_values("trade_date", kind="mergesort")
            df["trade_date"] = df["trade_date"].dt.strftime("%Y-%m-%d")
        if "sum_net_value" in df.columns:
            df["sum_net_value"] = pd.to_numeric(df["sum_net_value"], errors="coerce")
        if {"trade_date", "sum_net_value"}.issubset(df.columns):
            result["net_value"] = df[["trade_date", "sum_net_value"]].to_dict(orient="records")

    if metrics:
        result["performance"] = {
            "total_return": metrics.get("cum_return"),
            "max_drawdown": metrics.get("max_drawdown"),
            "sharpe_ratio": metrics.get("sharpe_ratio"),
        }

    return result


def build_results_payload(job: JobRecord) -> dict:
    summary_df = None
    merged_df = None
    metrics = None

    summary_path = job.files.get("backtest_summary.csv")
    if summary_path and Path(summary_path).exists():
        try:
            summary_df = pd.read_csv(summary_path)
        except Exception:
            summary_df = None

    merged_path = job.files.get("merged_net_value_with_sum.csv")
    if merged_path and Path(merged_path).exists():
        try:
            merged_df = pd.read_csv(merged_path)
        except Exception:
            merged_df = None

    metrics_path = job.files.get("metrics.json")
    if metrics_path and Path(metrics_path).exists():
        try:
            metrics = json.loads(Path(metrics_path).read_text(encoding="utf-8"))
        except Exception:
            metrics = None

    return assemble_results_payload(job, merged_df, summary_df, metrics)


def finalize_job_outputs(
    job: JobRecord,
    *,
    merged_df: pd.DataFrame,
    summary_df: Optional[pd.DataFrame],
    metrics: dict,
    strategy_path: Optional[Path],
    request_text: Optional[str],
) -> None:
    job_dir = Path(job.output_dir) if job.output_dir else None
    if job_dir is None:
        return
    job_dir.mkdir(parents=True, exist_ok=True)

    if strategy_path and Path(strategy_path).exists():
        strategy_copy = job_dir / "strategy.py"
        strategy_copy.write_text(Path(strategy_path).read_text(encoding="utf-8"), encoding="utf-8")
        register_job_file(job, "strategy.py", strategy_copy)

    if request_text:
        req_path = job_dir / "request.txt"
        req_path.write_text(request_text, encoding="utf-8")
        register_job_file(job, "request.txt", req_path)

    metrics_path = job_dir / "metrics.json"
    metrics_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    register_job_file(job, "metrics.json", metrics_path)

    merged_path = job_dir / "merged_net_value_with_sum.csv"
    merged_df.to_csv(merged_path, index=False)
    register_job_file(job, "merged_net_value_with_sum.csv", merged_path)

    if summary_df is not None and not summary_df.empty:
        summary_path = job_dir / "backtest_summary.csv"
        summary_df.to_csv(summary_path, index=False)
        register_job_file(job, "backtest_summary.csv", summary_path)

    job.result_payload = assemble_results_payload(job, merged_df, summary_df, metrics)


__all__ = [
    "assemble_results_payload",
    "build_results_payload",
    "finalize_job_outputs",
    "register_job_file",
]
