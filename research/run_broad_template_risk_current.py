from __future__ import annotations

import os
import sys
from pathlib import Path

from core.runtime_layout import get_research_runs_root

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from research import distinct_style_search_batch2 as b2
from research import search_broad_template_candidates as broad


OUTPUT_ROOT = get_research_runs_root(repo_root=ROOT) / "broad_template_risk_current_20230101_20251231"

SELECTED_NAMES = [
    "reversal_notiming_t1_compact_plus_softrisk",
    "reversal_notiming_t1_compact_plus_midrisk",
    "reversal_notiming_t1_compact_plus_tightrisk",
    "reversal_notiming_t1_compact_hold6_softrisk",
    "reversal_notiming_t1_compact_hold6_midrisk",
    "reversal_notiming_t1_compact_hold6_tightrisk",
    "reversal_loosemom_t1_compact_plus",
    "reversal_loosemom_t1_compact_hold6",
    "reversal_loosemom_t1_compact_plus_softrisk",
    "reversal_tighter_loosemom_t1_compact_plus",
    "reversal_tighter_loosemom_t1_compact_plus_softrisk",
]


def _update_threshold_flags(row: dict[str, object]) -> dict[str, object]:
    cum_return = row.get("cum_return")
    max_drawdown = row.get("max_drawdown")
    win_rate = row.get("win_rate")
    pass_win = int(win_rate is not None and float(win_rate) > 0.55)
    pass_drawdown = int(max_drawdown is not None and float(max_drawdown) <= 0.20)
    pass_return = int(cum_return is not None and float(cum_return) > 1.0)
    row["pass_win"] = pass_win
    row["pass_drawdown"] = pass_drawdown
    row["pass_return"] = pass_return
    row["pass_all"] = int(pass_win and pass_drawdown and pass_return)
    return row


def main() -> int:
    run_dir = OUTPUT_ROOT
    os.environ["SIGNAL_DATA_DIR"] = str(run_dir / "signal_data")
    os.environ["STOCK_DATA_DIR"] = str(run_dir / "stock_data")
    os.environ["TRADE_DATA_DIR"] = str(run_dir / "trade_data")
    os.environ["RETURN_DATE_DIR"] = str(run_dir / "return_date")
    os.environ["RETURN_DATE_WITH_RETURNS_DIR"] = str(run_dir / "return_date_with_returns")
    os.environ["NET_VALUE_UNIQUE_DATE_DIR"] = str(run_dir / "net_value_unique_date")

    cfg = broad.get_config()
    broad.validate_config(cfg)
    execution_policy = broad.get_execution_policy(cfg)
    stock_code_list = tuple(broad.resolve_backtest_stock_codes(cfg=cfg))
    start_time = str(cfg.backtest.start_time)
    end_time = str(cfg.backtest.end_time)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    start_read, end_read = broad.compute_trade_date_offset(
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

    candidate_map = {candidate.name: candidate for candidate in broad.CANDIDATE_SETS["all"]}
    missing = [name for name in SELECTED_NAMES if name not in candidate_map]
    if missing:
        raise KeyError(f"missing candidates: {missing}")

    strategy_dir = run_dir / "strategies"
    strategy_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, object]] = []
    price_cache = broad.SharedPriceFrameCache.from_mysql(
        stock_code_list,
        start_date=start_read,
        end_date=end_read,
        cfg=cfg,
        allow_missing=True,
        progress_desc="Preload",
        show_progress=False,
    )
    try:
        for name in SELECTED_NAMES:
            row = broad._run_candidate(
                candidate_map[name],
                cfg=cfg,
                execution_policy=execution_policy,
                stock_code_list=stock_code_list,
                price_cache=price_cache,
                strategy_dir=strategy_dir,
            )
            row = _update_threshold_flags(row)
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
    summary_path = b2._write_summary(rows, run_dir)
    print(summary_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

