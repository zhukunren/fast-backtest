"""Compare post-burst reclaim strategy paths without requiring MySQL stock enumeration.

The benchmark runs the same strategy and stock universe through:

* source_off_like: per-stock trade_function path with a Parquet-backed price_cache.
* panel_signals: Parquet panel fast path using strategy.build_panel_signals(panel).

This is intended for validating source=off market aggregate migration when the
local MySQL credentials are not available, while keeping the data set identical.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
import sys
from time import perf_counter
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.decisions import SignalDecisionArtifacts
from backtest.result import (
    CurvePayload,
    LedgerExecutionArtifacts,
    RunResult,
    VectorizedExecutionArtifacts,
)


DEFAULT_STRATEGY = "strategy_library/generated/codex_post_burst_quiet_reclaim.py"
DEFAULT_PANEL_PATH = "data/panel_cache/stock_daily.parquet"


def _split_csv(raw: object) -> tuple[str, ...]:
    return tuple(item for item in (str(part).strip() for part in str(raw or "").split(",")) if item)


def _compact_date(raw: object) -> str:
    ts = pd.to_datetime(raw, errors="raise").normalize()
    return ts.strftime("%Y%m%d")


def _resolve_panel_path(raw_path: str) -> Path:
    path = Path(str(raw_path or DEFAULT_PANEL_PATH)).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    path = path.resolve()
    if path.exists():
        return path
    if path.suffix == "":
        parquet_path = path.with_suffix(".parquet")
        if parquet_path.exists():
            return parquet_path
    raise FileNotFoundError(f"Parquet panel path not found: {path}")


def _manifest_path(panel_path: Path) -> Path:
    if panel_path.suffix.lower() == ".parquet":
        return panel_path.with_suffix(".manifest.json")
    return panel_path.with_name(f"{panel_path.name}.manifest.json")


def _load_manifest(panel_path: Path) -> dict[str, Any]:
    manifest = _manifest_path(panel_path)
    if not manifest.exists():
        return {}
    return json.loads(manifest.read_text(encoding="utf-8"))


def _default_end_date(panel_path: Path) -> str:
    manifest = _load_manifest(panel_path)
    max_trade_date = str(manifest.get("max_trade_date") or "").strip()
    if max_trade_date:
        return _compact_date(max_trade_date)
    return datetime.now().strftime("%Y%m%d")


def _load_panel_stock_codes(panel_path: Path, *, prefixes: tuple[str, ...], stock_limit: int) -> tuple[str, ...]:
    import pyarrow.compute as pc
    import pyarrow.dataset as ds

    dataset = ds.dataset(str(panel_path), format="parquet", partitioning="hive")
    if "stock_code" not in dataset.schema.names:
        raise ValueError(f"Parquet panel missing stock_code column: {panel_path}")
    table = dataset.to_table(columns=["stock_code"])
    unique_codes = pc.unique(table["stock_code"].combine_chunks()).to_pylist()
    codes = {
        str(code).strip().upper()
        for code in unique_codes
        if str(code or "").strip()
    }
    if prefixes:
        codes = {code for code in codes if code.startswith(prefixes)}
    ordered = tuple(sorted(codes, key=str.casefold))
    if stock_limit > 0:
        return ordered[:stock_limit]
    return ordered


def _read_window(start_date: str, end_date: str, *, offset_days: int, cfg) -> tuple[str, str]:
    if offset_days <= 0:
        return start_date, end_date
    from data.trade_calendar import compute_trade_date_offset

    start_read, end_read, *_ = compute_trade_date_offset(
        start_date,
        end_date,
        offset_days,
        cfg=cfg,
        exchange=cfg.tushare.exchange,
        cal_start=cfg.tushare.trade_cal_start,
        cal_end=cfg.tushare.trade_cal_end,
        allow_clamp=True,
        stock_code="ALL",
        offset_clamp_log=False,
    )
    return str(start_read), str(end_read)


def _build_base_cfg(args: argparse.Namespace, *, panel_path: Path, start_date: str, end_date: str):
    from config import apply_config_overrides, get_config

    overrides: dict[str, object] = {
        "strategy.module": str(args.strategy_module),
        "backtest.start_time": start_date,
        "backtest.end_time": end_date,
        "backtest.offset_days": int(args.offset_days),
        "backtest.universe_prefixes": args.prefixes,
        "run.profile_timing": True,
        "run.quiet": True,
        "run.plot_net_value": False,
        "run.compute_metrics": bool(args.compute_metrics),
        "run.fast_pipeline": True,
        "run.build_topn_trade_segments_report": False,
        "run.check_trade_calendar": False,
        "joblib.n_jobs": int(args.n_jobs),
        "panel.path": str(panel_path),
        "panel.batch_codes": int(args.panel_batch_codes),
        "panel.read_workers": int(args.panel_read_workers),
        "panel.inject_market_rank": False,
    }
    return apply_config_overrides(get_config(reload=True), overrides)


def _cfg_for_source_off(base_cfg):
    from dataclasses import replace

    return replace(
        base_cfg,
        panel=replace(base_cfg.panel, source="off", use_signal_hook=False, inject_market_rank=False),
    )


def _cfg_for_panel_signals(base_cfg):
    from dataclasses import replace

    return replace(
        base_cfg,
        panel=replace(base_cfg.panel, source="parquet", use_signal_hook=True, inject_market_rank=False),
    )


def _load_raw_frames_from_parquet(
    stock_codes: tuple[str, ...],
    *,
    panel_path: Path,
    start_read: str,
    end_read: str,
    columns: tuple[str, ...] | list[str] | None,
    cfg,
) -> dict[str, pd.DataFrame]:
    from data.market_panel import read_price_panel_from_parquet, split_panel_by_stock

    panel = read_price_panel_from_parquet(
        stock_codes,
        start_date=start_read,
        end_date=end_read,
        columns=columns,
        path=panel_path,
        cfg=cfg,
    )
    return split_panel_by_stock(panel, assume_normalized=True)


def _make_price_cache(frames: dict[str, pd.DataFrame], *, use_shared_cache: bool):
    if not use_shared_cache:
        return frames, None
    from core.caching.shared_price_cache import SharedPriceFrameCache

    shared_cache = SharedPriceFrameCache.from_frames(frames)
    return shared_cache, shared_cache


def _load_runtime(strategy_module: str):
    from core.execution_policy import get_execution_policy
    from core.strategy_spec import get_strategy_risk_config, get_strategy_spec
    from strategies import load_strategy

    strategy = load_strategy(strategy_module)
    spec = get_strategy_spec(module=strategy)
    risk_cfg = get_strategy_risk_config(module=strategy)
    return strategy, spec, risk_cfg, get_execution_policy


def _load_strategy_spec(strategy_module: str):
    from core.strategy_spec import get_strategy_spec
    from strategies import load_strategy

    strategy = load_strategy(strategy_module)
    return get_strategy_spec(module=strategy)


def _stage_timings(result: RunResult) -> dict[str, float]:
    return {
        str(key): float(value)
        for key, value in sorted(result.timings_sec.items(), key=lambda item: str(item[0]).casefold())
    }


def _df_digest(df: pd.DataFrame | None, *, columns: tuple[str, ...]) -> str | None:
    if df is None or df.empty:
        return None
    keep = [col for col in columns if col in df.columns]
    if not keep:
        return None
    work = df.loc[:, keep].copy()
    for col in keep:
        if "date" in col.lower():
            work[col] = pd.to_datetime(work[col], errors="coerce").dt.strftime("%Y-%m-%d")
    sort_cols = [col for col in ("trade_date", "stock_code", "score") if col in work.columns]
    if sort_cols:
        work = work.sort_values(sort_cols, kind="mergesort").reset_index(drop=True)
    payload = work.to_csv(index=False, float_format="%.12g")
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _result_payload(case: str, *, result: RunResult, elapsed_sec: float) -> dict[str, Any]:
    if not isinstance(result, RunResult) or not isinstance(result.payload, CurvePayload):
        raise TypeError("path comparison requires a curve RunResult")
    payload = result.payload
    signals = payload.decision_artifacts
    topn_df = signals.selected_df if isinstance(signals, SignalDecisionArtifacts) else None
    candidate_df = signals.candidate_df if isinstance(signals, SignalDecisionArtifacts) else None
    execution = payload.execution
    trade_segments_df = (
        execution.trade_segments_df
        if isinstance(execution, (VectorizedExecutionArtifacts, LedgerExecutionArtifacts))
        else None
    )
    net_value_df = payload.equity_curve
    metrics = payload.metrics
    final_trade_date = None
    if net_value_df is not None and not net_value_df.empty and "trade_date" in net_value_df.columns:
        final_trade_date = pd.to_datetime(net_value_df["trade_date"].iloc[-1]).strftime("%Y-%m-%d")
    final_net_value = metrics.final_net_value if metrics is not None else None
    max_drawdown = metrics.max_drawdown if metrics is not None else None
    return {
        "case": case,
        "elapsed_sec": float(elapsed_sec),
        "duration_sec": float(result.duration_sec or 0.0),
        "signal_stock_count": int(result.request.signal_stock_count),
        "final_net_value": None if final_net_value is None else float(final_net_value),
        "cumulative_return_pct": None if final_net_value is None else (float(final_net_value) - 1.0) * 100.0,
        "max_drawdown": None if max_drawdown is None else float(max_drawdown),
        "max_drawdown_pct": None if max_drawdown is None else float(max_drawdown) * 100.0,
        "actual_segment_trade_count": int(metrics.actual_segment_trade_count if metrics is not None else 0),
        "actual_segment_avg_trade_return": float(
            metrics.actual_segment_avg_trade_return if metrics is not None else 0.0
        ),
        "actual_segment_win_rate": float(metrics.actual_segment_win_rate if metrics is not None else 0.0),
        "stage_timings_sec": _stage_timings(result),
        "topn_rows": 0 if topn_df is None else int(len(topn_df)),
        "candidate_rows": 0 if candidate_df is None else int(len(candidate_df)),
        "trade_segment_rows": 0 if trade_segments_df is None else int(len(trade_segments_df)),
        "net_value_rows": 0 if net_value_df is None else int(len(net_value_df)),
        "final_trade_date": final_trade_date,
        "topn_digest": _df_digest(
            topn_df,
            columns=("trade_date", "stock_code", "score", "direction", "buy_signal", "sell_signal"),
        ),
        "net_value_digest": _df_digest(
            net_value_df,
            columns=("trade_date", "sum_net_value", "avg_net_value", "utilization_rate"),
        ),
        "has_execution": execution is not None,
    }


def _run_backtest(
    *,
    case: str,
    cfg,
    stock_codes: tuple[str, ...],
    price_cache: object | None,
) -> dict[str, Any]:
    from backtest.orchestration import run_backtest
    from runtime_lifecycle.reset import reset_runtime_state

    reset_runtime_state(clear_strategy_cache=True)
    strategy, spec, risk_cfg, get_execution_policy = _load_runtime(str(cfg.strategy.module))
    execution_policy = get_execution_policy(cfg)

    started = perf_counter()
    result = run_backtest(
        cfg.backtest.start_time,
        cfg.backtest.end_time,
        trade_func=strategy.trade_function,
        cfg=cfg,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
        stock_code_list=stock_codes,
        strategy=strategy,
        price_cache=price_cache,
        run_id=f"compare_post_burst_{case}",
    )
    elapsed = perf_counter() - started
    return _result_payload(case, result=result, elapsed_sec=elapsed)


def _compare_runs(source_off: dict[str, Any], panel_signals: dict[str, Any], *, tolerance: float) -> dict[str, Any]:
    def _delta(key: str) -> float | None:
        left = source_off.get(key)
        right = panel_signals.get(key)
        if left is None or right is None:
            return None
        return float(right) - float(left)

    final_delta = _delta("final_net_value")
    drawdown_delta = _delta("max_drawdown")
    return {
        "baseline": "source_off_like",
        "candidate": "panel_signals",
        "final_net_value_delta": final_delta,
        "final_net_value_abs_delta": None if final_delta is None else abs(final_delta),
        "max_drawdown_delta": drawdown_delta,
        "max_drawdown_abs_delta": None if drawdown_delta is None else abs(drawdown_delta),
        "signal_stock_count_delta": int(panel_signals.get("signal_stock_count", 0)) - int(source_off.get("signal_stock_count", 0)),
        "topn_rows_delta": int(panel_signals.get("topn_rows", 0)) - int(source_off.get("topn_rows", 0)),
        "topn_digest_equal": source_off.get("topn_digest") == panel_signals.get("topn_digest"),
        "net_value_digest_equal": source_off.get("net_value_digest") == panel_signals.get("net_value_digest"),
        "ok": (
            final_delta is not None
            and abs(final_delta) <= tolerance
            and drawdown_delta is not None
            and abs(drawdown_delta) <= tolerance
            and int(panel_signals.get("signal_stock_count", 0)) == int(source_off.get("signal_stock_count", 0))
            and source_off.get("topn_digest") == panel_signals.get("topn_digest")
            and source_off.get("net_value_digest") == panel_signals.get("net_value_digest")
        ),
        "tolerance": float(tolerance),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strategy-module", default=DEFAULT_STRATEGY)
    parser.add_argument("--panel-path", default=DEFAULT_PANEL_PATH)
    parser.add_argument("--start-date", default="20240102")
    parser.add_argument("--end-date", default="", help="Defaults to Parquet manifest max_trade_date.")
    parser.add_argument("--offset-days", type=int, default=250)
    parser.add_argument("--prefixes", default="300,301,688")
    parser.add_argument("--stock-limit", type=int, default=0, help="0 means all matching stocks.")
    parser.add_argument("--n-jobs", type=int, default=1)
    parser.add_argument("--panel-batch-codes", type=int, default=0)
    parser.add_argument("--panel-read-workers", type=int, default=1)
    parser.add_argument("--compute-metrics", action="store_true")
    parser.add_argument("--no-shared-cache", action="store_true")
    parser.add_argument("--tolerance", type=float, default=1e-10)
    parser.add_argument(
        "--json-out",
        default="output/tools/panel_benchmark/post_burst_reclaim_path_compare.json",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    panel_path = _resolve_panel_path(args.panel_path)
    start_date = _compact_date(args.start_date)
    end_date = _compact_date(args.end_date or _default_end_date(panel_path))
    prefixes = _split_csv(args.prefixes)
    args.prefixes = prefixes

    stock_codes = _load_panel_stock_codes(
        panel_path,
        prefixes=prefixes,
        stock_limit=max(0, int(args.stock_limit)),
    )
    if not stock_codes:
        raise SystemExit(f"No stock codes matched prefixes={prefixes!r} in {panel_path}")

    base_cfg = _build_base_cfg(args, panel_path=panel_path, start_date=start_date, end_date=end_date)
    start_read, end_read = _read_window(
        start_date,
        end_date,
        offset_days=int(args.offset_days),
        cfg=base_cfg,
    )

    print(
        "[COMPARE] "
        f"strategy={args.strategy_module} stocks={len(stock_codes)} "
        f"eval={start_date}-{end_date} read={start_read}-{end_read}"
    )

    spec_for_columns = _load_strategy_spec(str(args.strategy_module))
    frames = _load_raw_frames_from_parquet(
        stock_codes,
        panel_path=panel_path,
        start_read=start_read,
        end_read=end_read,
        columns=getattr(spec_for_columns, "price_columns", None),
        cfg=base_cfg,
    )
    missing = sorted(set(stock_codes) - set(frames), key=str.casefold)
    if missing:
        stock_codes = tuple(code for code in stock_codes if code in frames)
        print(f"[COMPARE] filtered missing price frames: missing={len(missing)} stocks={len(stock_codes)}")
    use_shared_cache = (not bool(args.no_shared_cache)) and int(args.n_jobs) > 1
    price_cache, owned_cache = _make_price_cache(frames, use_shared_cache=use_shared_cache)

    try:
        source_off = _run_backtest(
            case="source_off_like",
            cfg=_cfg_for_source_off(base_cfg),
            stock_codes=stock_codes,
            price_cache=price_cache,
        )
    finally:
        if owned_cache is not None:
            owned_cache.cleanup()

    panel_signals = _run_backtest(
        case="panel_signals",
        cfg=_cfg_for_panel_signals(base_cfg),
        stock_codes=stock_codes,
        price_cache=None,
    )

    summary = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "strategy_module": str(args.strategy_module),
        "panel_path": str(panel_path),
        "panel_manifest": _load_manifest(panel_path),
        "start_date": start_date,
        "end_date": end_date,
        "read_start_date": start_read,
        "read_end_date": end_read,
        "offset_days": int(args.offset_days),
        "stock_prefixes": list(prefixes),
        "stock_limit": int(args.stock_limit),
        "stock_count": len(stock_codes),
        "n_jobs": int(args.n_jobs),
        "source_off_price_cache": "SharedPriceFrameCache" if use_shared_cache else "dict_frames",
        "runs": {
            "source_off_like": source_off,
            "panel_signals": panel_signals,
        },
        "consistency": _compare_runs(source_off, panel_signals, tolerance=float(args.tolerance)),
    }

    out_path = Path(args.json_out)
    if not out_path.is_absolute():
        out_path = ROOT / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, ensure_ascii=True, indent=2), encoding="utf-8")

    print(f"[OK] compare summary written: {out_path}")
    for name, payload in summary["runs"].items():
        print(
            "[RESULT] "
            f"{name}: return={payload['cumulative_return_pct']} "
            f"max_dd={payload['max_drawdown_pct']} "
            f"signals={payload['signal_stock_count']} elapsed={payload['elapsed_sec']:.3f}s"
        )
    print(f"[CONSISTENCY] {summary['consistency']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
