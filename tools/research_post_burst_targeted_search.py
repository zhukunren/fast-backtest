"""Targeted filters around the high-return 2x2 post-burst variant."""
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
        close_pos_exclude_min=0.885,
        close_pos_exclude_max=0.930,
    )


def _variant_grid() -> list[tuple[str, dict[str, Any]]]:
    variants: list[tuple[str, dict[str, Any]]] = []
    base = _base()
    variants.append(("target_base_x0885_0930", dict(base)))

    # Buckets with poor realized win rate in trace_final_x0885_0930.
    single_filters = [
        ("pos_min0544", {"pos_min": 0.544}),
        ("pos_ex0732_0825", {"pos_exclude_min": 0.732, "pos_exclude_max": 0.825}),
        ("strong_min00583", {"strong_min": 0.0583}),
        ("strong_min00746", {"strong_min": 0.0746}),
        ("limit_ex00116_00142", {"limit_exclude_min": 0.0116, "limit_exclude_max": 0.0142}),
        ("burst_rank9", {"burst_rank_max": 9}),
        ("global_burst_rank_ex10_13", {"global_burst_rank_exclude_min": 10, "global_burst_rank_exclude_max": 13}),
        ("cp_ex0838_0864", {"close_pos_exclude_min": 0.838, "close_pos_exclude_max": 0.864}),
        ("cp_ex0838_0864_keep0930", {"close_pos_ranges": ((0.78, 0.838), (0.864, 0.960))}),
        ("ret5_min0203", {"ret5_min": 0.203, "burst_ret5_min": 0.203}),
        ("ret20_ex0243_0387", {"ret20_exclude_min": 0.243, "ret20_exclude_max": 0.387}),
        ("ret20_mid0387_120", {"ret20_min": 0.387, "ret20_max": 1.20, "burst_ret20_min": 0.387, "burst_ret20_max": 1.20}),
        ("ret20_lohi", {"ret20_ranges": ((0.02, 0.243), (0.387, 1.20))}),
    ]
    for name, extra in single_filters:
        variants.append((f"target_{name}", dict(base, **extra)))

    combos = [
        ("pos0544_str00583", ["pos_min0544", "strong_min00583"]),
        ("pos0544_brank9", ["pos_min0544", "burst_rank9"]),
        ("pos0544_cp_ex", ["pos_min0544", "cp_ex0838_0864_keep0930"]),
        ("pos0544_ret20_ex", ["pos_min0544", "ret20_ex0243_0387"]),
        ("str00583_cp_ex", ["strong_min00583", "cp_ex0838_0864_keep0930"]),
        ("str00583_brank9", ["strong_min00583", "burst_rank9"]),
        ("ret5_brank9", ["ret5_min0203", "burst_rank9"]),
        ("ret5_cp_ex", ["ret5_min0203", "cp_ex0838_0864_keep0930"]),
        ("ret20_ex_cp_ex", ["ret20_ex0243_0387", "cp_ex0838_0864_keep0930"]),
        ("pos_str_cp", ["pos_min0544", "strong_min00583", "cp_ex0838_0864_keep0930"]),
        ("pos_str_ret20", ["pos_min0544", "strong_min00583", "ret20_ex0243_0387"]),
        ("pos_cp_ret20", ["pos_min0544", "cp_ex0838_0864_keep0930", "ret20_ex0243_0387"]),
    ]
    lookup = {name: extra for name, extra in single_filters}
    for name, parts in combos:
        merged: dict[str, Any] = {}
        for part in parts:
            merged.update(lookup[part])
        variants.append((f"target_{name}", dict(base, **merged)))

    for take2 in (0.003, 0.005, 0.0075, 0.010):
        variants.append((f"target_pos0544_str00583_take2_{take2:.4f}", dict(base, pos_min=0.544, strong_min=0.0583, take_ret2=take2)))
        variants.append((f"target_cp_ex_take2_{take2:.4f}", dict(base, close_pos_ranges=((0.78, 0.838), (0.864, 0.960)), take_ret2=take2)))

    ret20_lohi = {"ret20_ranges": ((0.02, 0.243), (0.387, 1.20))}
    for take2 in (0.003, 0.005, 0.0075, 0.010, 0.0125):
        variants.append((f"target_ret20_lohi_take2_{take2:.4f}", dict(base, **ret20_lohi, take_ret2=take2)))
    for lo_hi, hi_lo in (
        (0.220, 0.360),
        (0.220, 0.380),
        (0.220, 0.400),
        (0.243, 0.360),
        (0.243, 0.400),
        (0.260, 0.360),
        (0.260, 0.387),
        (0.300, 0.400),
    ):
        variants.append(
            (
                f"target_ret20_ranges_{lo_hi:.3f}_{hi_lo:.3f}",
                dict(base, ret20_ranges=((0.02, lo_hi), (hi_lo, 1.20))),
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
    parser.add_argument("--json-out", default="output/tools/panel_benchmark/post_burst_targeted_search.json")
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

    print(f"[TARGET] stocks={len(stock_codes)} eval={start_date}-{end_date} read={start_read}-{end_read}")
    load_start = perf_counter()
    panel_features = _load_feature_panel(
        stock_codes,
        panel_path=panel_path,
        start_read=start_read,
        end_read=end_read,
        cfg=cfg,
    )
    panel_features = _add_research_features(panel_features)
    print(f"[TARGET] panel rows={len(panel_features)} load_sec={perf_counter() - load_start:.3f}")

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
            "[TARGET_VARIANT] "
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
    print("[TARGET_TOP_RETURN]")
    for row in sorted(completed, key=lambda r: float(r.get("cum_return_pct") or -1e18), reverse=True)[:10]:
        print(
            f"{row['name']}: ret={row.get('cum_return_pct')} dd={row.get('max_dd_pct')} "
            f"win={row.get('win_rate')} trades={row.get('trade_count')}"
        )
    print("[TARGET_TOP_WIN_WITH_RETURN]")
    filtered = [r for r in completed if float(r.get("cum_return_pct") or 0.0) > 400 and float(r.get("max_dd_pct") or 99.0) < 35]
    for row in sorted(filtered, key=lambda r: float(r.get("win_rate") or -1e18), reverse=True)[:10]:
        print(
            f"{row['name']}: ret={row.get('cum_return_pct')} dd={row.get('max_dd_pct')} "
            f"win={row.get('win_rate')} trades={row.get('trade_count')}"
        )
    print(f"[OK] wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
