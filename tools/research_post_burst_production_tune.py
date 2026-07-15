"""Production-path tune for codex_post_burst_quiet_reclaim.

This runs candidates through the V1 ``run_backtest`` orchestrator so transaction
costs, the configured stock universe, and the configured portfolio allocation
path match ``python main.py`` more closely than the lightweight research tools.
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


from config import apply_config_overrides, get_config  # noqa: E402
from backtest.decisions import SignalDecisionArtifacts  # noqa: E402
from backtest.result import (  # noqa: E402
    CurvePayload,
    LedgerExecutionArtifacts,
    VectorizedExecutionArtifacts,
)
from core.execution_policy import get_execution_policy  # noqa: E402
from core.strategy_spec import get_strategy_risk_config, get_strategy_spec  # noqa: E402
from runtime_lifecycle.reset import reset_runtime_state  # noqa: E402
from strategy_library.generated import codex_post_burst_quiet_reclaim as strat  # noqa: E402
from tools.research_post_burst_fine_search import _base_params  # noqa: E402
from tools.research_post_burst_variants import _base_setup, _dedupe_by_stock, _score, _sell_condition  # noqa: E402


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


def _with_ranges(params: dict[str, Any], low_hi: float, high_lo: float) -> dict[str, Any]:
    return dict(params, ret20_ranges=((0.02, low_hi), (high_lo, 1.20)))


def _variant_grid() -> list[tuple[str, dict[str, Any]]]:
    base = _base()
    no_split = dict(base)
    no_split_take2 = dict(base, take_ret2=0.0075)
    variants: list[tuple[str, dict[str, Any]]] = [
        ("prod_current_0243_0400", _with_ranges(base, 0.243, 0.400)),
        ("prod_ret20_0243_0420", _with_ranges(base, 0.243, 0.420)),
        ("prod_ret20_0243_0440", _with_ranges(base, 0.243, 0.440)),
        ("prod_ret20_0260_0400", _with_ranges(base, 0.260, 0.400)),
        ("prod_ret20_0220_0400", _with_ranges(base, 0.220, 0.400)),
        ("prod_ret20_0200_0400", _with_ranges(base, 0.200, 0.400)),
        ("prod_ret20_0243_0387", _with_ranges(base, 0.243, 0.387)),
        ("prod_no_ret20_split", no_split),
        ("prod_no_split_take2_00075", no_split_take2),
        ("prod_x0880_0935_ret20", _with_ranges(dict(base, close_pos_exclude_min=0.880, close_pos_exclude_max=0.935), 0.243, 0.400)),
        ("prod_x0880_0925_ret20", _with_ranges(dict(base, close_pos_exclude_min=0.880, close_pos_exclude_max=0.925), 0.243, 0.400)),
        ("prod_x0890_0930_ret20", _with_ranges(dict(base, close_pos_exclude_min=0.890, close_pos_exclude_max=0.930), 0.243, 0.400)),
    ]
    for pos_min in (0.48, 0.50, 0.52, 0.54, 0.56):
        variants.append((f"prod_no_split_pos{pos_min:.2f}", dict(no_split, pos_min=pos_min)))
        variants.append((f"prod_no_split_take2_pos{pos_min:.2f}", dict(no_split_take2, pos_min=pos_min)))

    close_pos_ranges = [
        ("cp_ex0835_0855", ((0.78, 0.835), (0.855, 0.885), (0.930, 0.960))),
        ("cp_ex0838_0864", ((0.78, 0.838), (0.864, 0.885), (0.930, 0.960))),
        ("cp_ex0840_0858", ((0.78, 0.840), (0.858, 0.885), (0.930, 0.960))),
        ("cp_keep0796_0835_0864_0885_0930_0960", ((0.796, 0.835), (0.864, 0.885), (0.930, 0.960))),
    ]
    for suffix, ranges in close_pos_ranges:
        variants.append((f"prod_no_split_{suffix}", dict(no_split, close_pos_ranges=ranges)))
        variants.append((f"prod_no_split_take2_{suffix}", dict(no_split_take2, close_pos_ranges=ranges)))

    for brank in (8, 10, 12):
        variants.append((f"prod_no_split_global_brank{brank}", dict(no_split, global_burst_rank_max=brank)))
        variants.append((f"prod_no_split_take2_global_brank{brank}", dict(no_split_take2, global_burst_rank_max=brank)))

    for quiet_min in (1.00, 1.10, 1.20, 1.30):
        variants.append((f"prod_no_split_global_quiet_min{quiet_min:.2f}", dict(no_split, global_quiet_ratio_min=quiet_min)))
        variants.append((f"prod_no_split_take2_global_quiet_min{quiet_min:.2f}", dict(no_split_take2, global_quiet_ratio_min=quiet_min)))

    for strong_min in (0.030, 0.045, 0.055, 0.065):
        variants.append((f"prod_no_split_strong{strong_min:.3f}", dict(no_split, strong_min=strong_min)))
        variants.append((f"prod_no_split_take2_strong{strong_min:.3f}", dict(no_split_take2, strong_min=strong_min)))

    for limit_min in (0.010, 0.014, 0.018, 0.022):
        variants.append((f"prod_no_split_limit_min{limit_min:.3f}", dict(no_split, limit_min=limit_min)))
        variants.append((f"prod_no_split_take2_limit_min{limit_min:.3f}", dict(no_split_take2, limit_min=limit_min)))

    combo_specs = [
        ("pos050_cp0838_0864", {"pos_min": 0.50, "close_pos_ranges": close_pos_ranges[1][1]}),
        ("pos050_quiet120", {"pos_min": 0.50, "global_quiet_ratio_min": 1.20}),
        ("pos050_brank12", {"pos_min": 0.50, "global_burst_rank_max": 12}),
        ("pos050_strong045", {"pos_min": 0.50, "strong_min": 0.045}),
        ("cp0838_0864_quiet120", {"close_pos_ranges": close_pos_ranges[1][1], "global_quiet_ratio_min": 1.20}),
        ("cp0838_0864_brank12", {"close_pos_ranges": close_pos_ranges[1][1], "global_burst_rank_max": 12}),
        ("quiet120_brank12", {"global_quiet_ratio_min": 1.20, "global_burst_rank_max": 12}),
    ]
    for suffix, extra in combo_specs:
        variants.append((f"prod_no_split_{suffix}", dict(no_split, **extra)))
        variants.append((f"prod_no_split_take2_{suffix}", dict(no_split_take2, **extra)))
    return variants


def _make_condition_func(params: dict[str, Any]):
    def _conditions(df: pd.DataFrame):
        setup = _base_setup(df, params)
        buy = _dedupe_by_stock(setup, df["stock_code"], int(params.get("cooldown", 3)))
        sell = _sell_condition(df, buy, params)
        score = _score(df, params)
        return buy, sell, score

    return _conditions


def _build_cfg(args: argparse.Namespace):
    overrides: dict[str, object] = {
        "strategy.module": "strategy_library/generated/codex_post_burst_quiet_reclaim.py",
        "backtest.start_time": str(args.start_date),
        "backtest.end_time": str(args.end_date),
        "run.profile_timing": False,
        "run.quiet": True,
        "run.plot_net_value": False,
        "run.compute_metrics": False,
        "run.build_topn_trade_segments_report": False,
        "run.fast_pipeline": True,
        "panel.source": "parquet",
        "panel.path": "data/panel_cache/stock_daily.parquet",
        "panel.use_signal_hook": True,
    }
    return apply_config_overrides(get_config(reload=True), overrides)


def _run_one(name: str, params: dict[str, Any], *, cfg) -> dict[str, Any]:
    from backtest.orchestration import run_backtest

    started = perf_counter()
    original = strat._build_raw_signal_conditions
    strat._build_raw_signal_conditions = _make_condition_func(params)
    try:
        reset_runtime_state(clear_strategy_cache=True)
        spec = get_strategy_spec(module=strat.Strategy)
        risk_cfg = get_strategy_risk_config(module=strat.Strategy)
        result = run_backtest(
            cfg.backtest.start_time,
            cfg.backtest.end_time,
            trade_func=strat.trade_function,
            cfg=cfg,
            spec=spec,
            execution_policy=get_execution_policy(cfg),
            risk_cfg=risk_cfg,
            strategy=strat.Strategy,
            run_id=f"prod_tune_{name}",
        )
        payload = result.payload
        metrics = payload.metrics if isinstance(payload, CurvePayload) else None
        execution = payload.execution if isinstance(payload, CurvePayload) else None
        cost_df = (
            execution.cost_summary_df
            if isinstance(execution, (VectorizedExecutionArtifacts, LedgerExecutionArtifacts))
            else None
        )
        decision_artifacts = (
            payload.decision_artifacts
            if isinstance(payload, CurvePayload)
            and isinstance(payload.decision_artifacts, SignalDecisionArtifacts)
            else None
        )
        topn_df = decision_artifacts.selected_df if decision_artifacts is not None else None
        final_net_value = metrics.final_net_value if metrics is not None else 0.0
        return {
            "name": name,
            "status": "completed",
            "final_net_value": float(final_net_value),
            "cum_return_pct": (float(final_net_value) - 1.0) * 100.0,
            "max_dd_pct": float(metrics.max_drawdown if metrics is not None else 0.0) * 100.0,
            "trade_count": int(metrics.actual_segment_trade_count if metrics is not None else 0),
            "avg_trade_return": float(
                metrics.actual_segment_avg_trade_return if metrics is not None else 0.0
            ),
            "win_rate": float(metrics.actual_segment_win_rate if metrics is not None else 0.0),
            "signal_stock_count": int(result.request.signal_stock_count),
            "topn_rows": 0 if topn_df is None else int(len(topn_df)),
            "cost_avg_pre_nv": None if cost_df is None or cost_df.empty else float(pd.to_numeric(cost_df["net_value_pre_cost"], errors="coerce").mean()),
            "cost_avg_post_nv": None if cost_df is None or cost_df.empty else float(pd.to_numeric(cost_df["net_value_post_cost"], errors="coerce").mean()),
            "elapsed_sec": perf_counter() - started,
        }
    finally:
        strat._build_raw_signal_conditions = original


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-date", default="20240102")
    parser.add_argument("--end-date", default="20261231")
    parser.add_argument("--start-variant", type=int, default=1)
    parser.add_argument("--max-variants", type=int, default=0)
    parser.add_argument("--json-out", default="output/tools/panel_benchmark/post_burst_production_tune.json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = _build_cfg(args)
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
        payload = _run_one(name, params, cfg=cfg)
        results.append(payload)
        print(
            "[PROD_VARIANT] "
            f"{idx}/{start_variant + len(variants) - 1} {name}: "
            f"ret={payload['cum_return_pct']:.2f} dd={payload['max_dd_pct']:.2f} "
            f"win={payload['win_rate']:.4f} trades={payload['trade_count']} "
            f"elapsed={payload['elapsed_sec']:.2f}s"
        )
        partial = {
            "generated_at": pd.Timestamp.now().isoformat(),
            "partial": True,
            "start_date": str(args.start_date),
            "end_date": str(args.end_date),
            "results": results,
        }
        out_path.write_text(json.dumps(partial, ensure_ascii=True, indent=2), encoding="utf-8")

    summary = {
        "generated_at": pd.Timestamp.now().isoformat(),
        "partial": False,
        "start_date": str(args.start_date),
        "end_date": str(args.end_date),
        "results": results,
    }
    out_path.write_text(json.dumps(summary, ensure_ascii=True, indent=2), encoding="utf-8")
    print("[PROD_TOP]")
    for row in sorted(results, key=lambda r: float(r.get("cum_return_pct") or -1e18), reverse=True):
        print(
            f"{row['name']}: ret={row.get('cum_return_pct')} dd={row.get('max_dd_pct')} "
            f"win={row.get('win_rate')} trades={row.get('trade_count')}"
        )
    print(f"[OK] wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
