from __future__ import annotations

import csv
import importlib.util
import os
import sys
import time
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(__file__).resolve().parent
TOOLS_DIR = ROOT / "tools"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from backtest.engine_batch import resolve_backtest_stock_codes
from backtest.portfolio_runner import run_portfolio_backtest_result
from config import get_config
from core.config_validator import validate_config
from core.execution_policy import get_execution_policy
from core.global_store import clear_memory_outputs, create_store
from core.strategy_spec import get_strategy_runtime_specs
from data import compute_trade_date_offset
from research.common.shared_price_cache import SharedPriceFrameCache
from core.market_timing import clear_timing_cache


OUTPUT_ROOT = ROOT / "research" / "_runs" / "standalone_distinct_module_scan_round1_20230101_20251231"

MODULE_NAMES = sorted(
    [
        "atr_percentile_launch_i6",
        "bandwalk_reset_reentry_i6",
        "bb_reclaim_runner_i10",
        "board_leader_gap_reclaim_i6",
        "board_leader_limitup_gene_i6",
        "board_leader_pullback_pivot_i6",
        "board_leader_shelf_break_i6",
        "cci_neg100_reclaim_i10",
        "close_strength_breakout_guard_i6",
        "closepos_pullback_rank_i6",
        "compression_breakout_quality_i6",
        "defensive_score_reentry_i6",
        "donchian_range_reset_i10",
        "exhaustion_shadow_reversal_i6",
        "focus_medium_quality_gate_i6",
        "gap_reclaim_sprint_i6",
        "gap_shelf_pivot_i6",
        "gen1007_native_i11",
        "gen1008_native_i10",
        "gen1011_vcp_breakout_native_i10",
        "gen1012_gap_reclaim_native_i10",
        "hammer_range_reversal_i10",
        "high_win_pullback_i6",
        "hybrid_oversold_reversal_i6",
        "keltner_midline_reentry_i10",
        "macd_floor_turn_i10",
        "macd_signal_hook_i6",
        "mfi_cooling_breakout_i10",
        "quality_pivot_rebound_i6",
        "roc_reacceleration_pivot_i6",
        "roc_shelf_resume_i6",
        "rsi_fastslow_stack_i10",
        "stair_step_compression_break_i6",
        "trend_pullback_i6",
        "trend_shock_reentry_i6",
        "vcp_breakout_guard_i6",
        "volatility_confirmed_reversal_i6",
        "volspike_dip_rebound_i10",
    ],
    key=str.casefold,
)


def _selected_module_names() -> list[str]:
    raw = str(os.environ.get("MODULES", "")).strip()
    if not raw:
        return list(MODULE_NAMES)
    selected = [name.strip() for name in raw.split(",") if name.strip()]
    missing = [name for name in selected if name not in MODULE_NAMES]
    if missing:
        raise KeyError(f"unknown modules: {missing}")
    return selected


def _redirect_run_dirs(run_dir: Path) -> None:
    os.environ["DATA_ROOT"] = str(run_dir)
    os.environ["SIGNAL_DATA_DIR"] = str(run_dir / "signal_data")
    os.environ["STOCK_DATA_DIR"] = str(run_dir / "stock_data")
    os.environ["TRADE_DATA_DIR"] = str(run_dir / "trade_data")
    os.environ["RETURN_DATE_DIR"] = str(run_dir / "return_date")
    os.environ["RETURN_DATE_WITH_RETURNS_DIR"] = str(run_dir / "return_date_with_returns")
    os.environ["NET_VALUE_UNIQUE_DATE_DIR"] = str(run_dir / "net_value_unique_date")


def _load_module(module_name: str) -> ModuleType:
    module_path = DATA_DIR / f"{module_name}.py"
    spec = importlib.util.spec_from_file_location(f"codex_module_scan_{module_name}", module_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载模块: {module_name}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _slot_count(module: ModuleType) -> int:
    meta = getattr(module, "STRATEGY_META", {}) or {}
    portfolio_num_j = int(meta.get("portfolio_num_j", 1) or 1)
    portfolio_num_i = int(meta.get("portfolio_num_i", 1) or 1)
    return portfolio_num_j * portfolio_num_i


def _run_module(
    module_name: str,
    *,
    cfg,
    execution_policy,
    stock_code_list: tuple[str, ...],
    price_cache: SharedPriceFrameCache,
) -> dict[str, object]:
    module = _load_module(module_name)
    slots = _slot_count(module)
    spec, risk_cfg = get_strategy_runtime_specs(module=module)
    store = create_store()
    clear_memory_outputs(store=store)
    clear_timing_cache()
    started = time.perf_counter()
    result = run_portfolio_backtest_result(
        str(cfg.backtest.start_time),
        str(cfg.backtest.end_time),
        trade_func=module.trade_function,
        store=store,
        cfg=cfg,
        spec=spec,
        execution_policy=execution_policy,
        risk_cfg=risk_cfg,
        price_cache=price_cache,
        stock_code_list=stock_code_list,
        strategy=module,
    )
    duration = time.perf_counter() - started
    cum_return = None if result.final_net_value is None else float(result.final_net_value - 1.0)
    max_drawdown = None if result.max_drawdown is None else float(result.max_drawdown)
    win_rate = float(result.actual_segment_win_rate or 0.0)
    trade_count = int(result.actual_segment_trade_count or 0)
    pass_slots = int(slots >= 6)
    pass_win = int(win_rate > 0.55)
    pass_drawdown = int(max_drawdown is not None and max_drawdown <= 0.20)
    pass_return = int(cum_return is not None and cum_return > 1.0)
    return {
        "name": module_name,
        "duration_sec": round(duration, 3),
        "cum_return": cum_return,
        "max_drawdown": max_drawdown,
        "win_rate": win_rate,
        "trade_count": trade_count,
        "slots": slots,
        "pass_slots": pass_slots,
        "pass_win": pass_win,
        "pass_drawdown": pass_drawdown,
        "pass_return": pass_return,
        "pass_all": int(pass_slots and pass_win and pass_drawdown and pass_return),
        "error": "",
    }


def _write_summary(rows: list[dict[str, object]], output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    summary_path = output_dir / "summary.csv"
    fieldnames = [
        "name",
        "duration_sec",
        "cum_return",
        "max_drawdown",
        "win_rate",
        "trade_count",
        "slots",
        "pass_slots",
        "pass_win",
        "pass_drawdown",
        "pass_return",
        "pass_all",
        "error",
    ]
    with summary_path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fieldnames})
    return summary_path


def _load_existing_rows(summary_path: Path) -> list[dict[str, object]]:
    if not summary_path.exists():
        return []
    with summary_path.open("r", newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        return [dict(row) for row in reader]


def main() -> int:
    run_dir = OUTPUT_ROOT
    _redirect_run_dirs(run_dir)
    summary_path = run_dir / "summary.csv"
    selected_names = _selected_module_names()
    existing_rows = _load_existing_rows(summary_path)
    existing_map = {str(row.get("name", "")).strip(): row for row in existing_rows}
    rows: list[dict[str, object]] = list(existing_rows)
    completed = set(existing_map)
    pending = [name for name in selected_names if name not in completed]

    cfg = get_config()
    validate_config(cfg)
    execution_policy = get_execution_policy(cfg)
    stock_code_list = tuple(resolve_backtest_stock_codes(cfg=cfg))
    start_time = str(cfg.backtest.start_time)
    end_time = str(cfg.backtest.end_time)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    start_read, end_read = compute_trade_date_offset(
        start_time,
        end_time,
        offset_days,
        cfg=cfg,
        exchange=cfg.tushare.exchange,
        cal_start=cfg.tushare.trade_cal_start,
        cal_end=cfg.tushare.trade_cal_end,
        allow_clamp=True,
        stock_code="ALL",
        offset_clamp_log=False,
    )

    price_cache = SharedPriceFrameCache.from_mysql(
        stock_code_list,
        start_date=start_read,
        end_date=end_read,
        cfg=cfg,
        allow_missing=True,
        progress_desc="Preload",
        show_progress=False,
    )
    try:
        total_count = len(selected_names)
        completed_selected = total_count - len(pending)
        for offset, module_name in enumerate(pending, start=1):
            try:
                row = _run_module(
                    module_name,
                    cfg=cfg,
                    execution_policy=execution_policy,
                    stock_code_list=stock_code_list,
                    price_cache=price_cache,
                )
            except Exception as exc:
                row = {
                    "name": module_name,
                    "duration_sec": 0.0,
                    "cum_return": None,
                    "max_drawdown": None,
                    "win_rate": 0.0,
                    "trade_count": 0,
                    "slots": None,
                    "pass_slots": 0,
                    "pass_win": 0,
                    "pass_drawdown": 0,
                    "pass_return": 0,
                    "pass_all": 0,
                    "error": repr(exc),
                }
            rows.append(row)
            rows.sort(
                key=lambda item: (
                    -int(item["pass_all"]),
                    -(float(item["cum_return"]) if item["cum_return"] not in (None, "") else -1e9),
                    float(item["max_drawdown"]) if item["max_drawdown"] not in (None, "") else 1e9,
                    -(float(item["win_rate"]) if item["win_rate"] not in (None, "") else -1e9),
                    str(item["name"]).casefold(),
                )
            )
            _write_summary(rows, run_dir)
            print(f"[{completed_selected + offset}/{total_count}] {row}")
    finally:
        price_cache.cleanup()

    rows.sort(
        key=lambda item: (
            -int(item["pass_all"]),
            -(float(item["cum_return"]) if item["cum_return"] not in (None, "") else -1e9),
            float(item["max_drawdown"]) if item["max_drawdown"] not in (None, "") else 1e9,
            -(float(item["win_rate"]) if item["win_rate"] not in (None, "") else -1e9),
            str(item["name"]).casefold(),
        )
    )
    summary_path = _write_summary(rows, run_dir)
    print(f"SUMMARY {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())



