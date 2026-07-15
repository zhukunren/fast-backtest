"""Trace one post-burst variant and export trade/feature diagnostics."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from time import perf_counter
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from core.constants import SIGNAL_COL_BUY  # noqa: E402
from core.strategy_spec import get_strategy_risk_config, get_strategy_spec  # noqa: E402
from strategy_library.generated import codex_post_burst_quiet_reclaim as strat  # noqa: E402
from tools.compare_post_burst_reclaim_paths import (  # noqa: E402
    DEFAULT_PANEL_PATH,
    _compact_date,
    _default_end_date,
    _load_panel_stock_codes,
    _read_window,
    _resolve_panel_path,
)
from tools.research_post_burst_fine_search import _base_params  # noqa: E402
from tools.research_post_burst_variants import (  # noqa: E402
    _add_research_features,
    _load_feature_panel,
    _make_signal_panel,
    _split_csv,
)


def _params_for(name: str) -> dict[str, Any]:
    base = _base_params()
    if name == "q8_b13":
        return dict(base, rank_max=8, quiet_rank_max=8, burst_rank_max=13)
    if name == "q8_b13_take0045":
        return dict(base, rank_max=8, quiet_rank_max=8, burst_rank_max=13, take_ret3=0.045)
    if name == "q8_b13_take0085":
        return dict(base, rank_max=8, quiet_rank_max=8, burst_rank_max=13, take_ret3=0.085)
    if name == "q8_b13_take2_h4":
        return dict(base, rank_max=8, quiet_rank_max=8, burst_rank_max=13, hold_days=4, take_ret2=0.005)
    if name == "q8_b13_take2_cp078_096":
        return dict(
            base,
            rank_max=8,
            quiet_rank_max=8,
            burst_rank_max=13,
            hold_days=4,
            take_ret2=0.005,
            close_pos_min=0.78,
            close_pos_max=0.96,
            burst_close_pos_min=0.78,
            burst_close_pos_max=0.96,
        )
    if name == "final_x0.885_0.930":
        return dict(
            base,
            rank_max=8,
            quiet_rank_max=8,
            burst_rank_max=13,
            hold_days=4,
            take_ret2=0.005,
            close_pos_min=0.78,
            close_pos_max=0.96,
            burst_close_pos_min=0.78,
            burst_close_pos_max=0.96,
            close_pos_exclude_min=0.885,
            close_pos_exclude_max=0.930,
        )
    if name == "final_x0.885_0.930_ret0.20_1.20":
        return dict(
            base,
            rank_max=8,
            quiet_rank_max=8,
            burst_rank_max=13,
            hold_days=4,
            take_ret2=0.005,
            close_pos_min=0.78,
            close_pos_max=0.96,
            burst_close_pos_min=0.78,
            burst_close_pos_max=0.96,
            close_pos_exclude_min=0.885,
            close_pos_exclude_max=0.930,
            ret20_min=0.20,
            ret20_max=1.20,
            burst_ret20_min=0.20,
            burst_ret20_max=1.20,
        )
    raise ValueError(f"unknown variant name: {name}")


def _build_cfg(args: argparse.Namespace, *, panel_path: Path, start_date: str, end_date: str):
    from config import apply_config_overrides, get_config

    overrides: dict[str, object] = {
        "strategy.module": "strategy_library/generated/codex_post_burst_quiet_reclaim.py",
        "backtest.start_time": start_date,
        "backtest.end_time": end_date,
        "backtest.offset_days": int(args.offset_days),
        "backtest.universe_prefixes": args.prefixes,
        "run.profile_timing": False,
        "run.quiet": True,
        "run.plot_net_value": False,
        "run.compute_metrics": False,
        "run.fast_pipeline": True,
        "run.build_topn_trade_segments_report": False,
        "run.check_trade_calendar": False,
        "joblib.n_jobs": 1,
        "panel.source": "parquet",
        "panel.path": str(panel_path),
        "panel.use_signal_hook": True,
        "panel.inject_market_rank": False,
    }
    return apply_config_overrides(get_config(reload=True), overrides)


def _normalize_date_series(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, errors="coerce").dt.normalize()


def _first_present(columns: pd.Index, names: tuple[str, ...]) -> str | None:
    by_key = {str(col).casefold(): str(col) for col in columns}
    for name in names:
        hit = by_key.get(name.casefold())
        if hit is not None:
            return hit
    return None


def _feature_rows_for_trades(
    trade_segments: pd.DataFrame,
    topn_df: pd.DataFrame,
    feature_panel: pd.DataFrame,
) -> pd.DataFrame:
    if trade_segments is None or trade_segments.empty:
        return pd.DataFrame()
    code_col = _first_present(trade_segments.columns, ("stock_code", "股票代码", "证券代码"))
    buy_date_col = _first_present(trade_segments.columns, ("买入日", "buy_date", "entry_date", "买入日期"))
    ret_col = _first_present(trade_segments.columns, ("盈亏", "收益率", "return", "trade_return", "实际收益率"))
    if code_col is None or buy_date_col is None:
        return trade_segments.copy()

    trades = trade_segments.copy()
    trades["_buy_date"] = _normalize_date_series(trades[buy_date_col])
    trades["_stock_code"] = trades[code_col].astype(str)
    if ret_col is not None:
        trades["_trade_return"] = pd.to_numeric(trades[ret_col], errors="coerce")

    buys = topn_df.loc[topn_df[SIGNAL_COL_BUY].fillna(False)].copy()
    buys["_signal_date"] = _normalize_date_series(buys["trade_date"])
    buys["_buy_date"] = (
        buys.groupby("stock_code", sort=False)["trade_date"]
        .shift(-1)
        .pipe(_normalize_date_series)
    )

    # The topn frame does not always contain the next trade day for the same stock,
    # so map by topn signal date fallback after matching buy date below.
    feat_cols = [
        "trade_date",
        "stock_code",
        "score",
        "ret_1",
        "ret_3",
        "ret_5",
        "ret_20",
        "ret_60",
        "range_pct",
        "close_pos",
        "upper_shadow_pct",
        "vol_ratio",
        "amount_ratio",
        "seed_ret_1",
        "seed_ret_3",
        "seed_ret_5",
        "pbqr_score",
        "pbqr_rank",
        "burst_score",
        "burst_rank",
        "pos_ratio",
        "strong_ratio",
        "limit_ratio",
        "median_ret_5",
        "median_ret_20",
        "dev_ma10",
        "dev_ma20",
        "ma10_slope5",
        "high_prox20",
        "quiet_ratio",
    ]
    features = feature_panel.loc[:, [c for c in feat_cols if c in feature_panel.columns]].copy()
    features["_signal_date"] = _normalize_date_series(features["trade_date"])
    features["_stock_code"] = features["stock_code"].astype(str)

    merged = trades.merge(
        buys.loc[:, ["stock_code", "trade_date", "score"]].rename(
            columns={"stock_code": "_stock_code", "trade_date": "_signal_date", "score": "topn_score"}
        ),
        on=["_stock_code"],
        how="left",
    )
    merged["_signal_date"] = _normalize_date_series(merged["_signal_date"])
    merged["_days_from_signal"] = (merged["_buy_date"] - merged["_signal_date"]).dt.days
    merged = merged.loc[merged["_days_from_signal"].between(0, 7, inclusive="both")].copy()
    merged = merged.sort_values(["_stock_code", "_buy_date", "_days_from_signal"], kind="mergesort")
    merged = merged.drop_duplicates(subset=["_stock_code", "_buy_date"], keep="first")
    merged = merged.merge(features, on=["_stock_code", "_signal_date"], how="left", suffixes=("", "_feature"))
    return merged


def _write_summary(enriched: pd.DataFrame, out_dir: Path) -> dict[str, Any]:
    summary: dict[str, Any] = {"rows": int(len(enriched))}
    if enriched.empty or "_trade_return" not in enriched.columns:
        return summary
    summary["win_rate"] = float((enriched["_trade_return"] > 0).mean())
    summary["avg_return"] = float(enriched["_trade_return"].mean())
    summary["sum_return"] = float(enriched["_trade_return"].sum())
    bucket_rows = []
    for col in ("pos_ratio", "strong_ratio", "limit_ratio", "pbqr_rank", "burst_rank", "close_pos", "ret_5", "ret_20"):
        if col not in enriched.columns:
            continue
        values = pd.to_numeric(enriched[col], errors="coerce")
        valid = enriched.loc[values.notna()].copy()
        if valid.empty:
            continue
        valid["_bucket"] = pd.qcut(values.loc[values.notna()], q=min(5, int(values.notna().sum())), duplicates="drop")
        grouped = valid.groupby("_bucket", observed=True)
        table = grouped["_trade_return"].agg(["count", "mean", "sum"]).reset_index()
        table["win_rate"] = grouped["_trade_return"].apply(lambda s: float((s > 0).mean())).to_numpy()
        table.insert(0, "feature", col)
        bucket_rows.append(table)
    if bucket_rows:
        bucket_df = pd.concat(bucket_rows, ignore_index=True)
        bucket_df.to_csv(out_dir / "feature_buckets.csv", index=False, encoding="utf-8-sig")
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", default="q8_b13")
    parser.add_argument("--panel-path", default=DEFAULT_PANEL_PATH)
    parser.add_argument("--start-date", default="20240102")
    parser.add_argument("--end-date", default="")
    parser.add_argument("--offset-days", type=int, default=250)
    parser.add_argument("--prefixes", default="300,301,688")
    parser.add_argument("--stock-limit", type=int, default=0)
    parser.add_argument("--out-dir", default="output/tools/panel_benchmark/post_burst_trace_q8_b13")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    panel_path = _resolve_panel_path(args.panel_path)
    start_date = _compact_date(args.start_date)
    end_date = _compact_date(args.end_date or _default_end_date(panel_path))
    args.prefixes = _split_csv(args.prefixes)
    stock_codes = _load_panel_stock_codes(panel_path, prefixes=args.prefixes, stock_limit=max(0, int(args.stock_limit)))
    cfg = _build_cfg(args, panel_path=panel_path, start_date=start_date, end_date=end_date)
    start_read, end_read = _read_window(start_date, end_date, offset_days=int(args.offset_days), cfg=cfg)
    spec = get_strategy_spec(module=strat.Strategy)
    risk_cfg = get_strategy_risk_config(module=strat.Strategy)
    from core.execution_policy import get_execution_policy

    execution_policy = get_execution_policy(cfg)
    resolved_window = (
        start_read,
        end_read,
        pd.to_datetime(start_date, format="%Y%m%d", errors="raise").normalize(),
        pd.to_datetime(end_date, format="%Y%m%d", errors="raise").normalize(),
    )
    del resolved_window  # kept for parity with the research tools

    started = perf_counter()
    panel_features = _load_feature_panel(
        stock_codes,
        panel_path=panel_path,
        start_read=start_read,
        end_read=end_read,
        cfg=cfg,
    )
    panel_features = _add_research_features(panel_features)
    params = _params_for(str(args.variant))
    signal_panel, diag = _make_signal_panel(panel_features, params)

    from backtest.allocation.allocator import build_trade_segments
    from backtest.engine_batch_panel import build_panel_signal_batch_result
    from backtest.netvalue.merge import merge_net_value_result_from_trading_dfs
    from backtest.signal.processor import run_signal_pipeline

    batch_result = build_panel_signal_batch_result(
        signal_panel,
        price_frames_by_stock=None,
        price_panel=panel_features,
        stock_code_list=list(stock_codes),
        stock_industry_map=None,
        compute_metrics=False,
        execution_policy=execution_policy,
        resolved_window=(
            start_read,
            end_read,
            pd.to_datetime(start_date, format="%Y%m%d", errors="raise").normalize(),
            pd.to_datetime(end_date, format="%Y%m%d", errors="raise").normalize(),
        ),
        spec=spec,
        cfg=cfg,
    )
    signal_result = run_signal_pipeline(
        return_data=True,
        start_time=cfg.backtest.start_time,
        end_time=cfg.backtest.end_time,
        trade_func=strat.trade_function,
        signal_frames=batch_result.signal_frames,
        price_frames=batch_result.price_frames,
        cfg=cfg,
        spec=spec,
        strategy=strat.Strategy,
    )
    allocation_result = build_trade_segments(
        signal_df=signal_result.topn_df,
        candidate_df=signal_result.candidate_df,
        price_frames=batch_result.price_frames,
        trade_days=signal_result.trade_days,
        trade_func=strat.trade_function,
        execution_policy=execution_policy,
        cfg=cfg,
        spec=spec,
    )
    merge_result = merge_net_value_result_from_trading_dfs(
        allocation_result.trading_dfs,
        accounting_mode="close",
        trade_days=signal_result.trade_days,
        execution_policy=execution_policy,
        cfg=cfg,
        spec=spec,
        risk_cfg=risk_cfg,
    )
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    signal_result.topn_df.to_csv(out_dir / "topn.csv", index=False, encoding="utf-8-sig")
    merge_result.trade_segments_df.to_csv(out_dir / "trade_segments.csv", index=False, encoding="utf-8-sig")
    enriched = _feature_rows_for_trades(merge_result.trade_segments_df, signal_result.topn_df, panel_features)
    enriched.to_csv(out_dir / "trade_features.csv", index=False, encoding="utf-8-sig")
    final_net_value = float(merge_result.merged_df["sum_net_value"].iloc[-1])
    from backtest.result import compute_max_drawdown

    summary = {
        "variant": str(args.variant),
        "diag": diag,
        "final_net_value": final_net_value,
        "cum_return_pct": (final_net_value - 1.0) * 100.0,
        "max_dd_pct": float(compute_max_drawdown(merge_result.merged_df["sum_net_value"])) * 100.0,
        "elapsed_sec": perf_counter() - started,
        "feature_summary": _write_summary(enriched, out_dir),
        "trade_segment_columns": list(merge_result.trade_segments_df.columns),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=True, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
