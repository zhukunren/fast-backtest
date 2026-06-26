"""Targeted search for q8/b13 with the fast take-ret2 exit.

This is a research-only helper. It reuses the same panel-signal backtest chain
as the other post-burst tools and explores filters that may lift the 2x2 win
rate without giving back the high return from the take_ret2/hold4 exit.
"""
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


def _with_both_ret20(params: dict[str, Any], lo: float, hi: float) -> dict[str, Any]:
    return dict(params, ret20_min=lo, ret20_max=hi, burst_ret20_min=lo, burst_ret20_max=hi)


def _with_both_close_pos(params: dict[str, Any], lo: float, hi: float) -> dict[str, Any]:
    return dict(params, close_pos_min=lo, close_pos_max=hi, burst_close_pos_min=lo, burst_close_pos_max=hi)


def _variant_grid() -> list[tuple[str, dict[str, Any]]]:
    variants: list[tuple[str, dict[str, Any]]] = []
    base = _base_take2()
    variants.append(("take2_base_q8_b13", dict(base)))

    for lo, hi in (
        (0.010, 0.055),
        (0.014, 0.055),
        (0.018, 0.055),
        (0.018, 0.040),
        (0.018, 0.030),
        (0.018, 0.025),
        (0.022, 0.055),
        (0.025, 0.070),
    ):
        variants.append((f"take2_lim{lo:.3f}_{hi:.3f}", dict(base, limit_min=lo, limit_max=hi)))

    for lo, hi in (
        (0.20, 0.90),
        (0.30, 0.90),
        (0.30, 0.80),
        (0.38, 0.76),
        (0.38, 0.90),
        (0.45, 0.90),
    ):
        variants.append((f"take2_ret20both_{lo:.2f}_{hi:.2f}", _with_both_ret20(base, lo, hi)))

    for lo, hi in (
        (0.74, 0.96),
        (0.78, 0.96),
        (0.78, 0.90),
        (0.79, 0.86),
        (0.80, 0.92),
        (0.84, 1.01),
    ):
        variants.append((f"take2_cp_both_{lo:.2f}_{hi:.2f}", _with_both_close_pos(base, lo, hi)))

    for brank in (4, 5, 6, 7, 8, 10, 13):
        variants.append((f"take2_brank{brank}", dict(base, burst_rank_max=brank)))

    for qrank in (4, 6, 8, 10):
        for brank in (4, 6, 8, 10, 13):
            variants.append(
                (
                    f"take2_q{qrank}_b{brank}",
                    dict(base, rank_max=qrank, quiet_rank_max=qrank, burst_rank_max=brank),
                )
            )

    for limit_lo, limit_hi in ((0.014, 0.055), (0.018, 0.055), (0.018, 0.040), (0.018, 0.030)):
        for ret_lo, ret_hi in ((0.20, 0.90), (0.30, 0.90), (0.30, 0.80), (0.38, 0.76)):
            params = _with_both_ret20(dict(base, limit_min=limit_lo, limit_max=limit_hi), ret_lo, ret_hi)
            variants.append((f"take2_lim{limit_lo:.3f}_{limit_hi:.3f}_ret{ret_lo:.2f}_{ret_hi:.2f}", params))

    for cp_lo, cp_hi in ((0.78, 0.96), (0.78, 0.90), (0.79, 0.86), (0.80, 0.92)):
        for ret_lo, ret_hi in ((0.20, 0.90), (0.30, 0.90), (0.30, 0.80), (0.38, 0.76)):
            params = _with_both_ret20(_with_both_close_pos(base, cp_lo, cp_hi), ret_lo, ret_hi)
            variants.append((f"take2_cp{cp_lo:.2f}_{cp_hi:.2f}_ret{ret_lo:.2f}_{ret_hi:.2f}", params))

    for limit_lo, limit_hi in ((0.014, 0.055), (0.018, 0.055), (0.018, 0.040)):
        for cp_lo, cp_hi in ((0.78, 0.96), (0.78, 0.90), (0.79, 0.86)):
            params = _with_both_close_pos(dict(base, limit_min=limit_lo, limit_max=limit_hi), cp_lo, cp_hi)
            variants.append((f"take2_lim{limit_lo:.3f}_{limit_hi:.3f}_cp{cp_lo:.2f}_{cp_hi:.2f}", params))

    for limit_lo, limit_hi in ((0.014, 0.055), (0.018, 0.055), (0.018, 0.040)):
        for cp_lo, cp_hi in ((0.78, 0.96), (0.78, 0.90), (0.79, 0.86)):
            for ret_lo, ret_hi in ((0.30, 0.90), (0.30, 0.80), (0.38, 0.76)):
                params = _with_both_ret20(
                    _with_both_close_pos(dict(base, limit_min=limit_lo, limit_max=limit_hi), cp_lo, cp_hi),
                    ret_lo,
                    ret_hi,
                )
                variants.append(
                    (
                        f"take2_lim{limit_lo:.3f}_{limit_hi:.3f}_cp{cp_lo:.2f}_{cp_hi:.2f}_ret{ret_lo:.2f}_{ret_hi:.2f}",
                        params,
                    )
                )

    for stop in (-0.025, -0.035, -0.045, -0.055, -0.070):
        variants.append((f"take2_stop1_{stop:.3f}", dict(base, stop_ret1=stop)))
    for hold in (3, 4, 5):
        for stop in (-0.035, -0.045, -0.055):
            variants.append((f"take2_h{hold}_stop1_{stop:.3f}", dict(base, hold_days=hold, stop_ret1=stop)))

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
    parser.add_argument("--json-out", default="output/tools/panel_benchmark/post_burst_take2_search.json")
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

    print(f"[TAKE2] stocks={len(stock_codes)} eval={start_date}-{end_date} read={start_read}-{end_read}")
    load_start = perf_counter()
    panel_features = _load_feature_panel(
        stock_codes,
        panel_path=panel_path,
        start_read=start_read,
        end_read=end_read,
        cfg=cfg,
    )
    panel_features = _add_research_features(panel_features)
    print(f"[TAKE2] panel rows={len(panel_features)} load_sec={perf_counter() - load_start:.3f}")

    variants = _variant_grid()
    start_variant = max(1, int(args.start_variant))
    if start_variant > 1:
        variants = variants[start_variant - 1 :]
    if int(args.max_variants) > 0:
        variants = variants[: int(args.max_variants)]

    results: list[dict[str, Any]] = []
    for offset, (name, params) in enumerate(variants, start=0):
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
            "[TAKE2_VARIANT] "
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
    top = sorted(completed, key=lambda r: float(r.get("cum_return_pct") or -1e18), reverse=True)[:10]
    print("[TAKE2_TOP_RETURN]")
    for row in top:
        print(
            f"{row['name']}: ret={row.get('cum_return_pct')} dd={row.get('max_dd_pct')} "
            f"win={row.get('win_rate')} trades={row.get('trade_count')}"
        )
    top_win = sorted(completed, key=lambda r: float(r.get("win_rate") or -1e18), reverse=True)[:10]
    print("[TAKE2_TOP_WIN]")
    for row in top_win:
        print(
            f"{row['name']}: ret={row.get('cum_return_pct')} dd={row.get('max_dd_pct')} "
            f"win={row.get('win_rate')} trades={row.get('trade_count')}"
        )
    print(f"[OK] wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
