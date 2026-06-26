"""Micro search around the q8/b13 post-burst 2x2 peak."""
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


def _q8_base() -> dict[str, Any]:
    return dict(_base_params(), rank_max=8, quiet_rank_max=8, burst_rank_max=13)


def _without(params: dict[str, Any], *keys: str) -> dict[str, Any]:
    out = dict(params)
    for key in keys:
        out.pop(key, None)
    return out


def _micro_variants() -> list[tuple[str, dict[str, Any]]]:
    variants: list[tuple[str, dict[str, Any]]] = []
    base = _q8_base()
    variants.append(("micro_q8_b13", dict(base)))

    for limit_min, limit_max in ((0.010, 0.055), (0.014, 0.055), (0.018, 0.055), (0.018, 0.030), (0.018, 0.025)):
        variants.append((f"micro_lim{limit_min:.3f}_{limit_max:.3f}", dict(base, limit_min=limit_min, limit_max=limit_max)))

    for m20_min, m20_max in ((0.02, 0.90), (0.10, 0.90), (0.20, 0.80), (0.30, 0.80), (0.30, 0.90), (0.38, 0.76)):
        variants.append((f"micro_ret20_{m20_min:.2f}_{m20_max:.2f}", dict(base, ret20_min=m20_min, ret20_max=m20_max)))

    for b20_min, b20_max in ((0.10, 0.90), (0.20, 0.85), (0.30, 0.80), (0.38, 0.76), (0.20, 1.10)):
        variants.append(
            (
                f"micro_bret20_{b20_min:.2f}_{b20_max:.2f}",
                dict(base, burst_ret20_min=b20_min, burst_ret20_max=b20_max),
            )
        )

    for cp_min, cp_max in ((0.74, 0.96), (0.78, 0.96), (0.80, 0.94), (0.78, 0.90), (0.84, 1.01)):
        variants.append(
            (
                f"micro_bcp{cp_min:.2f}_{cp_max:.2f}",
                dict(base, burst_close_pos_min=cp_min, burst_close_pos_max=cp_max),
            )
        )

    for b_rank in (4, 5, 6, 7, 8, 9):
        p = dict(base, burst_rank_max=b_rank, rank_max=12, quiet_rank_max=8)
        variants.append((f"micro_brank{b_rank}_q8", p))

    for q_rank in (6, 8, 10, 12):
        for b_rank in (4, 6, 8, 13):
            variants.append(
                (
                    f"micro_q{q_rank}_b{b_rank}",
                    dict(base, rank_max=q_rank, quiet_rank_max=q_rank, burst_rank_max=b_rank),
                )
            )

    for take in (0.030, 0.040, 0.045, 0.050, 0.060):
        for hold in (3, 4, 5):
            variants.append((f"micro_exit_h{hold}_t{take:.3f}", dict(base, hold_days=hold, take_ret3=take)))

    for stop in (-0.035, -0.045, -0.055, -0.070):
        variants.append((f"micro_stop{stop:.3f}", dict(base, stop_ret3=stop)))

    combos = [
        ("micro_combo_lim_m20", dict(base, limit_min=0.018, limit_max=0.055, burst_ret20_min=0.30, burst_ret20_max=0.80)),
        ("micro_combo_brank6_m20", dict(base, burst_rank_max=6, rank_max=12, burst_ret20_min=0.30, burst_ret20_max=0.80)),
        ("micro_combo_bcp_m20", dict(base, burst_close_pos_min=0.78, burst_close_pos_max=0.96, burst_ret20_min=0.30, burst_ret20_max=0.80)),
        ("micro_combo_lim_exit", dict(base, limit_min=0.018, limit_max=0.055, hold_days=4, take_ret3=0.040)),
        ("micro_combo_m20_exit", dict(base, burst_ret20_min=0.30, burst_ret20_max=0.80, hold_days=4, take_ret3=0.040)),
        (
            "micro_combo_all",
            dict(
                base,
                limit_min=0.018,
                limit_max=0.055,
                burst_close_pos_min=0.78,
                burst_close_pos_max=0.96,
                burst_ret20_min=0.30,
                burst_ret20_max=0.80,
                hold_days=4,
                take_ret3=0.040,
            ),
        ),
    ]
    variants.extend(combos)

    for hold in (2, 3, 4):
        for take2 in (0.005, 0.010, 0.020, 0.030, 0.045):
            params = dict(base, hold_days=hold, take_ret2=take2)
            variants.append((f"micro_take2_h{hold}_t{take2:.3f}", params))
            variants.append(
                (
                    f"micro_take2only_h{hold}_t{take2:.3f}",
                    _without(dict(base, hold_days=hold, take_ret2=take2), "take_ret3"),
                )
            )

    for hold in (3, 4):
        for take5 in (0.030, 0.050, 0.070, 0.090):
            variants.append((f"micro_take5_h{hold}_t{take5:.3f}", dict(base, hold_days=hold, take_ret5=take5)))

    for stop1 in (-0.025, -0.035, -0.045, -0.055):
        variants.append((f"micro_stop1_{stop1:.3f}", dict(base, stop_ret1=stop1)))
        variants.append(
            (
                f"micro_stop1_take2_{stop1:.3f}",
                dict(base, stop_ret1=stop1, take_ret2=0.010, hold_days=3),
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
    parser.add_argument("--json-out", default="output/tools/panel_benchmark/post_burst_micro_search.json")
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

    print(f"[MICRO] stocks={len(stock_codes)} eval={start_date}-{end_date} read={start_read}-{end_read}")
    load_start = perf_counter()
    panel_features = _load_feature_panel(
        stock_codes,
        panel_path=panel_path,
        start_read=start_read,
        end_read=end_read,
        cfg=cfg,
    )
    panel_features = _add_research_features(panel_features)
    print(f"[MICRO] panel rows={len(panel_features)} load_sec={perf_counter() - load_start:.3f}")

    variants = _micro_variants()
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
            "[MICRO_VARIANT] "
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
    print("[MICRO_TOP]")
    for row in top:
        print(
            f"{row['name']}: ret={row.get('cum_return_pct')} dd={row.get('max_dd_pct')} "
            f"win={row.get('win_rate')} trades={row.get('trade_count')}"
        )
    print(f"[OK] wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
