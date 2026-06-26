"""Final targeted tuning around the best segmented take2 variant."""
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


def _base() -> dict[str, Any]:
    return dict(
        _base_params(),
        rank_max=8,
        quiet_rank_max=8,
        burst_rank_max=13,
        hold_days=4,
        take_ret2=0.005,
        close_pos_min=0.78,
        close_pos_max=0.96,
        burst_close_pos_min=0.78,
        burst_close_pos_max=0.96,
        close_pos_exclude_min=0.890,
        close_pos_exclude_max=0.930,
    )


def _with_ret20(params: dict[str, Any], lo: float, hi: float) -> dict[str, Any]:
    return dict(params, ret20_min=lo, ret20_max=hi, burst_ret20_min=lo, burst_ret20_max=hi)


def _variant_grid() -> list[tuple[str, dict[str, Any]]]:
    variants: list[tuple[str, dict[str, Any]]] = []
    base = _base()
    variants.append(("final_base_x0890_0930", dict(base)))

    for ex_lo in (0.880, 0.885, 0.890, 0.895, 0.900):
        for ex_hi in (0.915, 0.920, 0.925, 0.930, 0.935, 0.940):
            if ex_hi <= ex_lo:
                continue
            variants.append(
                (
                    f"final_x{ex_lo:.3f}_{ex_hi:.3f}",
                    dict(base, close_pos_exclude_min=ex_lo, close_pos_exclude_max=ex_hi),
                )
            )

    for ret_lo, ret_hi in (
        (0.10, 1.20),
        (0.15, 1.20),
        (0.20, 1.20),
        (0.25, 1.20),
        (0.30, 1.20),
        (0.35, 1.20),
        (0.20, 1.00),
        (0.25, 1.00),
        (0.30, 1.00),
        (0.35, 1.00),
        (0.25, 0.90),
        (0.30, 0.90),
    ):
        variants.append((f"final_ret{ret_lo:.2f}_{ret_hi:.2f}", _with_ret20(base, ret_lo, ret_hi)))

    for ex_lo, ex_hi in ((0.885, 0.925), (0.885, 0.930), (0.890, 0.925), (0.890, 0.930), (0.895, 0.935)):
        for ret_lo, ret_hi in ((0.15, 1.20), (0.20, 1.20), (0.25, 1.20), (0.25, 1.00), (0.30, 1.00)):
            variants.append(
                (
                    f"final_x{ex_lo:.3f}_{ex_hi:.3f}_ret{ret_lo:.2f}_{ret_hi:.2f}",
                    _with_ret20(
                        dict(base, close_pos_exclude_min=ex_lo, close_pos_exclude_max=ex_hi),
                        ret_lo,
                        ret_hi,
                    ),
                )
            )

    for pos_min in (0.50, 0.54, 0.58, 0.60, 0.62, 0.66):
        variants.append((f"final_pos{pos_min:.2f}", dict(base, pos_min=pos_min)))
    for strong_min in (0.018, 0.030, 0.045, 0.060):
        for strong_max in (0.16, 0.20, 0.24):
            variants.append((f"final_str{strong_min:.3f}_{strong_max:.2f}", dict(base, strong_min=strong_min, strong_max=strong_max)))
    for limit_min, limit_max in ((-0.01, 0.10), (-0.01, 0.06), (0.004, 0.06), (0.010, 0.06), (0.014, 0.06), (0.014, 0.04)):
        variants.append((f"final_lim{limit_min:.3f}_{limit_max:.3f}", dict(base, limit_min=limit_min, limit_max=limit_max)))

    for brank in (6, 7, 8, 9, 10, 11, 12, 13):
        variants.append((f"final_brank{brank}", dict(base, burst_rank_max=brank)))
    for qrank in (6, 7, 8, 9, 10):
        variants.append((f"final_qrank{qrank}", dict(base, rank_max=qrank, quiet_rank_max=qrank)))
    for mode in ("hybrid", "burst", "pbqr", "quiet"):
        variants.append((f"final_score_{mode}", dict(base, score_mode=mode)))

    for take2 in (0.003, 0.005, 0.0075, 0.010):
        variants.append((f"final_take2_{take2:.4f}", dict(base, take_ret2=take2)))
    for stop1 in (-0.025, -0.035, -0.045):
        variants.append((f"final_stop1_{stop1:.3f}", dict(base, stop_ret1=stop1)))
    for hold in (3, 4, 5):
        variants.append((f"final_hold{hold}", dict(base, hold_days=hold)))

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
    parser.add_argument("--json-out", default="output/tools/panel_benchmark/post_burst_final_tune.json")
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

    print(f"[FINAL_TUNE] stocks={len(stock_codes)} eval={start_date}-{end_date} read={start_read}-{end_read}")
    load_start = perf_counter()
    panel_features = _load_feature_panel(
        stock_codes,
        panel_path=panel_path,
        start_read=start_read,
        end_read=end_read,
        cfg=cfg,
    )
    panel_features = _add_research_features(panel_features)
    print(f"[FINAL_TUNE] panel rows={len(panel_features)} load_sec={perf_counter() - load_start:.3f}")

    variants = _variant_grid()
    start_variant = max(1, int(args.start_variant))
    if start_variant > 1:
        variants = variants[start_variant - 1 :]
    if int(args.max_variants) > 0:
        variants = variants[: int(args.max_variants)]

    out_path = Path(args.json_out)
    if not out_path.is_absolute():
        out_path = ROOT / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)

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
            "[FINAL_VARIANT] "
            f"{idx}/{start_variant + len(variants) - 1} {name}: "
            f"ret={payload.get('cum_return_pct')} dd={payload.get('max_dd_pct')} "
            f"win={payload.get('win_rate')} trades={payload.get('trade_count')} "
            f"elapsed={payload.get('elapsed_sec'):.2f}s"
        )
        partial = {
            "generated_at": pd.Timestamp.now().isoformat(),
            "partial": True,
            "start_date": start_date,
            "end_date": end_date,
            "stock_count": len(stock_codes),
            "variant_count": len(results),
            "results": results,
        }
        out_path.write_text(json.dumps(partial, ensure_ascii=True, indent=2), encoding="utf-8")

    summary = {
        "generated_at": pd.Timestamp.now().isoformat(),
        "partial": False,
        "start_date": start_date,
        "end_date": end_date,
        "stock_count": len(stock_codes),
        "variant_count": len(results),
        "results": results,
    }
    out_path.write_text(json.dumps(summary, ensure_ascii=True, indent=2), encoding="utf-8")
    completed = [r for r in results if r.get("status") == "completed"]
    for label, key in (("FINAL_TOP_RETURN", "cum_return_pct"), ("FINAL_TOP_WIN", "win_rate")):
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
