"""Fine search for segmented close-position filters on the take2 q8/b13 setup."""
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
    _run_variant,
    _split_csv,
)


def _base_take2() -> dict[str, Any]:
    return dict(
        _base_params(),
        rank_max=8,
        quiet_rank_max=8,
        burst_rank_max=13,
        hold_days=4,
        take_ret2=0.005,
    )


def _both_cp(params: dict[str, Any], lo: float, hi: float) -> dict[str, Any]:
    return dict(params, close_pos_min=lo, close_pos_max=hi, burst_close_pos_min=lo, burst_close_pos_max=hi)


def _both_ret20(params: dict[str, Any], lo: float, hi: float) -> dict[str, Any]:
    return dict(params, ret20_min=lo, ret20_max=hi, burst_ret20_min=lo, burst_ret20_max=hi)


def _variant_grid() -> list[tuple[str, dict[str, Any]]]:
    base = _base_take2()
    variants: list[tuple[str, dict[str, Any]]] = []

    for lo in (0.76, 0.77, 0.78, 0.79):
        for hi in (0.88, 0.885, 0.89, 0.91, 0.92, 0.94, 0.95, 0.96, 0.98):
            if hi <= lo:
                continue
            variants.append((f"seg_cp{lo:.3f}_{hi:.3f}", _both_cp(base, lo, hi)))

    range_sets = {
        "a": ((0.78, 0.825), (0.857, 0.885), (0.921, 0.960)),
        "b": ((0.78, 0.825), (0.857, 0.885)),
        "c": ((0.78, 0.830), (0.860, 0.890), (0.920, 0.960)),
        "d": ((0.78, 0.840), (0.860, 0.890), (0.920, 0.960)),
        "e": ((0.78, 0.850), (0.920, 0.960)),
        "f": ((0.78, 0.885), (0.921, 0.960)),
        "g": ((0.78, 0.820), (0.840, 0.885), (0.920, 0.960)),
        "h": ((0.78, 0.835), (0.855, 0.885), (0.930, 0.980)),
    }
    for name, ranges in range_sets.items():
        variants.append((f"seg_ranges_{name}", dict(base, close_pos_ranges=ranges)))
        variants.append((f"seg_ranges_{name}_pos062", dict(base, close_pos_ranges=ranges, pos_min=0.62)))
        variants.append((f"seg_ranges_{name}_lim025", dict(base, close_pos_ranges=ranges, limit_max=0.025)))

    for hi in (0.90, 0.92, 0.94, 0.96):
        params = _both_cp(base, 0.78, hi)
        variants.append((f"seg_cp078_{hi:.2f}_pos062", dict(params, pos_min=0.62)))
        variants.append((f"seg_cp078_{hi:.2f}_pos060", dict(params, pos_min=0.60)))
        variants.append((f"seg_cp078_{hi:.2f}_lim025", dict(params, limit_max=0.025)))
        variants.append((f"seg_cp078_{hi:.2f}_lim014_025", dict(params, limit_min=0.014, limit_max=0.025)))
        variants.append((f"seg_cp078_{hi:.2f}_brank7", dict(params, burst_rank_max=7)))
        variants.append((f"seg_cp078_{hi:.2f}_score_burst", dict(params, score_mode="burst")))
        variants.append((f"seg_cp078_{hi:.2f}_score_pbqr", dict(params, score_mode="pbqr")))

    for hi in (0.90, 0.92, 0.94, 0.96):
        for ret_lo, ret_hi in ((0.20, 1.20), (0.25, 1.20), (0.30, 1.20), (0.35, 1.20), (0.30, 1.00)):
            variants.append(
                (
                    f"seg_cp078_{hi:.2f}_ret{ret_lo:.2f}_{ret_hi:.2f}",
                    _both_ret20(_both_cp(base, 0.78, hi), ret_lo, ret_hi),
                )
            )

    for exclude_lo, exclude_hi in ((0.885, 0.921), (0.890, 0.930), (0.850, 0.860), (0.822, 0.857)):
        variants.append(
            (
                f"seg_cp078_096_x{exclude_lo:.3f}_{exclude_hi:.3f}",
                dict(_both_cp(base, 0.78, 0.96), close_pos_exclude_min=exclude_lo, close_pos_exclude_max=exclude_hi),
            )
        )

    return variants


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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel-path", default=DEFAULT_PANEL_PATH)
    parser.add_argument("--start-date", default="20240102")
    parser.add_argument("--end-date", default="")
    parser.add_argument("--offset-days", type=int, default=250)
    parser.add_argument("--prefixes", default="300,301,688")
    parser.add_argument("--stock-limit", type=int, default=0)
    parser.add_argument("--max-variants", type=int, default=0)
    parser.add_argument("--start-variant", type=int, default=1)
    parser.add_argument("--json-out", default="output/tools/panel_benchmark/post_burst_segment_search.json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    panel_path = _resolve_panel_path(args.panel_path)
    start_date = _compact_date(args.start_date)
    end_date = _compact_date(args.end_date or _default_end_date(panel_path))
    args.prefixes = _split_csv(args.prefixes)
    stock_codes = _load_panel_stock_codes(panel_path, prefixes=args.prefixes, stock_limit=max(0, int(args.stock_limit)))
    if not stock_codes:
        raise SystemExit("No stock codes matched.")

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

    print(f"[SEG] stocks={len(stock_codes)} eval={start_date}-{end_date} read={start_read}-{end_read}")
    load_start = perf_counter()
    panel_features = _load_feature_panel(
        stock_codes,
        panel_path=panel_path,
        start_read=start_read,
        end_read=end_read,
        cfg=cfg,
    )
    panel_features = _add_research_features(panel_features)
    print(f"[SEG] panel rows={len(panel_features)} load_sec={perf_counter() - load_start:.3f}")

    variants = _variant_grid()
    start_variant = max(1, int(args.start_variant))
    if start_variant > 1:
        variants = variants[start_variant - 1 :]
    if int(args.max_variants) > 0:
        variants = variants[: int(args.max_variants)]

    results: list[dict[str, Any]] = []
    for offset, (name, params) in enumerate(variants):
        idx = start_variant + offset
        payload = _run_variant(
            name=name,
            params=params,
            panel_features=panel_features,
            stock_codes=stock_codes,
            cfg=cfg,
            spec=spec,
            risk_cfg=risk_cfg,
            execution_policy=execution_policy,
            resolved_window=resolved_window,
        )
        results.append(payload)
        print(
            "[SEG_VARIANT] "
            f"{idx}/{start_variant + len(variants) - 1} {name}: "
            f"ret={payload.get('cum_return_pct')} dd={payload.get('max_dd_pct')} "
            f"win={payload.get('win_rate')} trades={payload.get('trade_count')} "
            f"elapsed={payload.get('elapsed_sec'):.2f}s"
        )

    out_path = Path(args.json_out)
    if not out_path.is_absolute():
        out_path = ROOT / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    summary = {
        "generated_at": pd.Timestamp.now().isoformat(),
        "start_date": start_date,
        "end_date": end_date,
        "stock_count": len(stock_codes),
        "variant_count": len(results),
        "results": results,
    }
    out_path.write_text(json.dumps(summary, ensure_ascii=True, indent=2), encoding="utf-8")
    completed = [r for r in results if r.get("status") == "completed"]
    for label, key in (("SEG_TOP_RETURN", "cum_return_pct"), ("SEG_TOP_WIN", "win_rate")):
        print(f"[{label}]")
        for row in sorted(completed, key=lambda r: float(r.get(key) or -1e18), reverse=True)[:10]:
            print(
                f"{row['name']}: ret={row.get('cum_return_pct')} dd={row.get('max_dd_pct')} "
                f"win={row.get('win_rate')} trades={row.get('trade_count')}"
            )
    print(f"[OK] wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
