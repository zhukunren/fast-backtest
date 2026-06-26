"""Fine search around 2x2 post-burst reclaim variants.

This script reuses the production panel-signal backtest chain from
``research_post_burst_variants.py`` and only changes candidate rule params.
It is intentionally a research tool; it does not modify the strategy module.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import replace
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
from tools.research_post_burst_variants import (  # noqa: E402
    _add_research_features,
    _load_feature_panel,
    _run_variant,
    _split_csv,
)


def _base_params() -> dict[str, Any]:
    return {
        "pos_min": 0.42,
        "strong_min": 0.018,
        "strong_max": 0.22,
        "limit_max": 0.18,
        "median5_min": -0.06,
        "median20_min": -0.12,
        "ret1_min": -0.025,
        "ret1_max": 0.055,
        "range_max": 0.045,
        "close_pos_min": 0.65,
        "upper_max": 0.34,
        "vol_min": 0.0,
        "vol_max": 1.20,
        "ma10_guard": 0.97,
        "ret20_min": 0.02,
        "ret20_max": 0.90,
        "amount_min": 4000.0,
        "cooldown": 3,
        "hold_days": 4,
        "score_mode": "hybrid",
        "family": "hybrid",
        "rank_max": 6,
        "quiet_rank_max": 6,
        "burst_rank_max": 12,
        "burst_ret1_min": 0.085,
        "burst_ret1_max": 0.19,
        "burst_ret3_min": 0.12,
        "burst_ret5_min": 0.18,
        "burst_ret5_max": 0.72,
        "burst_prev_ret1_min": -0.03,
        "burst_close_pos_min": 0.74,
        "burst_body_min": 0.25,
        "burst_upper_max": 0.26,
        "burst_vol_min": 1.0,
        "burst_amount_min": 3500.0,
        "take_ret3": 0.065,
        "stop_ret3": -0.055,
        "ma_stop": True,
        "ma_stop_guard": 0.965,
    }


def _without(params: dict[str, Any], *keys: str) -> dict[str, Any]:
    out = dict(params)
    for key in keys:
        out.pop(key, None)
    return out


def _fine_variants() -> list[tuple[str, dict[str, Any]]]:
    variants: list[tuple[str, dict[str, Any]]] = []
    base = _base_params()
    variants.append(("fine_seed_q6_b12", dict(base)))

    for brank in (9, 10, 11, 12, 13, 14):
        variants.append((f"fine_q6_b{brank}", dict(base, burst_rank_max=brank)))

    for hold in (2, 3, 4, 5, 6):
        for take in (None, 0.045, 0.065, 0.085, 0.105):
            params = dict(base, hold_days=hold)
            name_take = "none" if take is None else f"{take:.3f}"
            if take is None:
                params = _without(params, "take_ret3")
            else:
                params["take_ret3"] = take
            variants.append((f"fine_exit_h{hold}_t{name_take}", params))

    for qrank in (4, 5, 6, 7, 8):
        for brank in (10, 11, 12, 13):
            variants.append(
                (
                    f"fine_q{qrank}_b{brank}",
                    dict(base, rank_max=qrank, quiet_rank_max=qrank, burst_rank_max=brank),
                )
            )

    for r3 in (0.10, 0.12, 0.14, 0.16, 0.18):
        for r5 in (0.16, 0.18, 0.20, 0.22, 0.26):
            variants.append(
                (
                    f"fine_burst_r3{r3:.2f}_r5{r5:.2f}",
                    dict(base, burst_ret3_min=r3, burst_ret5_min=r5),
                )
            )

    for cp in (0.62, 0.65, 0.70, 0.75):
        for rmax in (0.040, 0.045, 0.052):
            variants.append((f"fine_quiet_cp{cp:.2f}_r{rmax:.3f}", dict(base, close_pos_min=cp, range_max=rmax)))

    for upper in (0.18, 0.22, 0.26, 0.30):
        for body in (0.20, 0.25, 0.32):
            variants.append(
                (
                    f"fine_burst_u{upper:.2f}_body{body:.2f}",
                    dict(base, burst_upper_max=upper, burst_body_min=body),
                )
            )

    for pos_min in (0.42, 0.48, 0.54, 0.60):
        for strong_min in (0.018, 0.030, 0.045, 0.060):
            variants.append(
                (
                    f"fine_mkt_pos{pos_min:.2f}_str{strong_min:.3f}",
                    dict(base, pos_min=pos_min, strong_min=strong_min),
                )
            )

    for mode in ("hybrid", "pbqr", "burst", "quiet"):
        variants.append((f"fine_score_{mode}", dict(base, score_mode=mode)))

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
    parser.add_argument("--start-variant", type=int, default=1)
    parser.add_argument("--max-variants", type=int, default=0)
    parser.add_argument("--portfolio", default="2x2", choices=["1x1", "2x2"])
    parser.add_argument("--json-out", default="output/tools/panel_benchmark/post_burst_fine_search.json")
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
    if args.portfolio == "1x1":
        spec = replace(spec, top_n=1, portfolio_num_j=1, portfolio_num_i=1)
    risk_cfg = get_strategy_risk_config(module=strat.Strategy)
    from core.execution_policy import get_execution_policy

    execution_policy = get_execution_policy(cfg)
    resolved_window = (
        start_read,
        end_read,
        pd.to_datetime(start_date, format="%Y%m%d", errors="raise").normalize(),
        pd.to_datetime(end_date, format="%Y%m%d", errors="raise").normalize(),
    )

    print(
        "[FINE] "
        f"stocks={len(stock_codes)} portfolio={args.portfolio} eval={start_date}-{end_date} read={start_read}-{end_read}"
    )
    load_start = perf_counter()
    panel_features = _load_feature_panel(
        stock_codes,
        panel_path=panel_path,
        start_read=start_read,
        end_read=end_read,
        cfg=cfg,
    )
    panel_features = _add_research_features(panel_features)
    print(f"[FINE] panel rows={len(panel_features)} load_sec={perf_counter() - load_start:.3f}")

    variants = _fine_variants()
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
            "[FINE_VARIANT] "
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
        "portfolio": args.portfolio,
        "start_date": start_date,
        "end_date": end_date,
        "stock_count": len(stock_codes),
        "variant_count": len(results),
        "results": results,
    }
    out_path.write_text(json.dumps(summary, ensure_ascii=True, indent=2), encoding="utf-8")
    completed = [r for r in results if r.get("status") == "completed"]
    top = sorted(completed, key=lambda r: float(r.get("cum_return_pct") or -1e18), reverse=True)[:10]
    print("[FINE_TOP]")
    for row in top:
        print(
            f"{row['name']}: ret={row.get('cum_return_pct')} dd={row.get('max_dd_pct')} "
            f"win={row.get('win_rate')} trades={row.get('trade_count')}"
        )
    print(f"[OK] wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
