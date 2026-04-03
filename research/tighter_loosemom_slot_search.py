from __future__ import annotations

import csv
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backtest.engine_batch import resolve_backtest_stock_codes
from backtest.portfolio_runner import run_portfolio_backtest_result
from config import get_config
from core.config_validator import validate_config
from core.execution_policy import get_execution_policy
from core.runtime_layout import get_research_runs_root
from core.strategy_spec import get_strategy_runtime_specs
from core.runtime_cache import clear_runtime_cache, create_runtime_cache
from data import compute_trade_date_offset
from core.shared_price_cache import SharedPriceFrameCache
from research.common.strategy_proxy import load_strategy_proxy
from core.market_timing import clear_timing_cache


RESEARCH_RUNS_ROOT = get_research_runs_root(repo_root=ROOT)
OUTPUT_ROOT = RESEARCH_RUNS_ROOT / "tighter_loosemom_slot_search_20230101_20251231"
SOURCE_PATH = (
    RESEARCH_RUNS_ROOT
    / "broad_template_risk_current_20230101_20251231"
    / "strategies"
    / "reversal_tighter_loosemom_t1_compact_plus.py"
)

SLOT_CONFIGS = [
    ("tighter_loosemom_j1_i6", 1, 6),
    ("tighter_loosemom_j2_i3", 2, 3),
    ("tighter_loosemom_j3_i2", 3, 2),
    ("tighter_loosemom_j4_i2", 4, 2),
    ("tighter_loosemom_j5_i2", 5, 2),
    ("tighter_loosemom_j6_i1", 6, 1),
]

SUMMARY_FIELDS = [
    "name",
    "portfolio_num_j",
    "portfolio_num_i",
    "slots",
    "cum_return",
    "max_drawdown",
    "win_rate",
    "trade_count",
    "pass_win",
    "pass_drawdown",
    "pass_return",
    "pass_all",
]


def _write_summary(rows: list[dict[str, object]], run_dir: Path) -> Path:
    path = run_dir / "summary.csv"
    run_dir.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=SUMMARY_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return path


def main() -> int:
    run_dir = OUTPUT_ROOT
    os.environ["SIGNAL_DATA_DIR"] = str(run_dir / "signal_data")
    os.environ["STOCK_DATA_DIR"] = str(run_dir / "stock_data")
    os.environ["TRADE_DATA_DIR"] = str(run_dir / "trade_data")
    os.environ["RETURN_DATE_DIR"] = str(run_dir / "return_date")
    os.environ["RETURN_DATE_WITH_RETURNS_DIR"] = str(run_dir / "return_date_with_returns")
    os.environ["NET_VALUE_UNIQUE_DATE_DIR"] = str(run_dir / "net_value_unique_date")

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

    rows: list[dict[str, object]] = []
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
        for name, portfolio_num_j, portfolio_num_i in SLOT_CONFIGS:
            module = load_strategy_proxy(
                alias=name,
                source_path=SOURCE_PATH,
                portfolio_num_j=portfolio_num_j,
                portfolio_num_i=portfolio_num_i,
            )
            spec, risk_cfg = get_strategy_runtime_specs(module=module)
            runtime_cache = create_runtime_cache()
            clear_runtime_cache(runtime_cache=runtime_cache)
            clear_timing_cache()
            result = run_portfolio_backtest_result(
                str(cfg.backtest.start_time),
                str(cfg.backtest.end_time),
                trade_func=module.trade_function,
                cfg=cfg,
                spec=spec,
                execution_policy=execution_policy,
                risk_cfg=risk_cfg,
                price_cache=price_cache,
                stock_code_list=stock_code_list,
                strategy=module,
            )
            cum_return = None if result.final_net_value is None else float(result.final_net_value - 1.0)
            max_drawdown = None if result.max_drawdown is None else float(result.max_drawdown)
            win_rate = float(result.actual_segment_win_rate or 0.0)
            trade_count = int(result.actual_segment_trade_count or 0)
            slots = portfolio_num_j * portfolio_num_i
            row = {
                "name": name,
                "portfolio_num_j": portfolio_num_j,
                "portfolio_num_i": portfolio_num_i,
                "slots": slots,
                "cum_return": cum_return,
                "max_drawdown": max_drawdown,
                "win_rate": win_rate,
                "trade_count": trade_count,
                "pass_win": int(win_rate > 0.55),
                "pass_drawdown": int(max_drawdown is not None and max_drawdown <= 0.20),
                "pass_return": int(cum_return is not None and cum_return > 1.0),
                "pass_all": int(
                    slots >= 6
                    and (cum_return is not None and cum_return > 1.0)
                    and (max_drawdown is not None and max_drawdown <= 0.20)
                    and (win_rate > 0.55)
                ),
            }
            rows.append(row)
            print(row)
    finally:
        price_cache.cleanup()

    rows.sort(
        key=lambda item: (
            -int(item["pass_all"]),
            -(float(item["cum_return"]) if item["cum_return"] is not None else -1e9),
            float(item["max_drawdown"]) if item["max_drawdown"] is not None else 1e9,
            -(float(item["win_rate"]) if item["win_rate"] is not None else -1e9),
        )
    )
    summary_path = _write_summary(rows, run_dir)
    print(summary_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())



