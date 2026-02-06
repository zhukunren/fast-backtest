"""
多策略顺序回测入口：依次运行 strategies/builtin 下的策略。
"""
from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional

ROOT = Path(__file__).resolve().parents[1]
# 将仓库根目录加入 sys.path，确保脚本直接运行时可以找到 config 等模块
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 安全默认：避免误删全局 CSV / 弹出多窗口
os.environ.setdefault("CLEAR_ALL_TABLES", "0")
os.environ.setdefault("PLOT_NET_VALUE", os.environ.get("PLOT_NET_VALUE", "0"))

from config import get_config
from core import (
    clear_memory_outputs,
    create_store,
    get_strategy_spec,
    set_strategy_module,
    build_run_metadata,
    create_run_id,
    write_run_metadata,
    get_run_logger,
)
from core.config_validator import validate_config
from core.execution_policy import get_execution_policy
from backtest import run_portfolio_backtest
from backtest.metrics import compute_max_drawdown
from strategies import load_strategy
from strategies.strategy_utils import clear_timing_cache


def clear_output_files(cfg, *, store=None) -> None:
    """清理输出文件"""
    for p in [
        cfg.paths.signal_data,
        cfg.paths.stock_data,
        cfg.paths.trade_data,
        cfg.paths.return_date,
        cfg.paths.return_date_with_returns,
        cfg.paths.net_value_unique_date,
    ]:
        p = Path(p)
        if not p.is_dir():
            continue
        for child in sorted(p.iterdir(), key=lambda x: str(x.name).casefold()):
            if not child.is_file():
                continue
            if child.suffix.lower() not in {".csv", ".xlsx", ".xls"}:
                continue
            child.unlink()
    print("输出目录清理完成")
    clear_memory_outputs(store=store)


BASE_OUTPUT = ROOT / "output" / "multi_strategy"


@dataclass
class StrategyResult:
    module: str
    status: str
    duration: float
    output_dir: Path
    cum_return: Optional[float] = None
    max_drawdown: Optional[float] = None
    error: Optional[str] = None


def discover_builtin_modules() -> List[str]:
    builtin_dir = ROOT / "strategies" / "builtin"
    modules: List[str] = []
    for path in sorted(builtin_dir.glob("*.py"), key=lambda p: p.name.casefold()):
        stem = path.stem
        if stem in {"__init__", "common"} or stem.startswith("__"):
            continue
        modules.append(f"strategies.builtin.{stem}")
    return modules


def prepare_env(module: str, base_output: Path) -> Path:
    slug = module.split(".")[-1]
    out_root = base_output / slug
    env_map = {
        "STRATEGY_MODULE": module,
        "DATA_ROOT": str(out_root),
        "SIGNAL_DATA_DIR": str(out_root / "signal_data"),
        "STOCK_DATA_DIR": str(out_root / "stock_data"),
        "TRADE_DATA_DIR": str(out_root / "trade_data"),
        "RETURN_DATE_DIR": str(out_root / "return_date"),
        "RETURN_DATE_WITH_RETURNS_DIR": str(out_root / "return_date_with_returns"),
        "NET_VALUE_UNIQUE_DATE_DIR": str(out_root / "net_value_unique_date"),
        "CLEAR_OUTPUTS": os.environ.get("CLEAR_OUTPUTS", "1"),
        "CLEAR_ALL_TABLES": "0",
    }
    for k, v in env_map.items():
        os.environ[k] = str(v)
    out_root.mkdir(parents=True, exist_ok=True)
    return out_root


def _select_targets(argv: Iterable[str], discovered: List[str]) -> List[str]:
    if not argv:
        return discovered
    wanted = []
    for raw in argv:
        token = raw.strip()
        if not token:
            continue
        if "." not in token:
            token = f"strategies.builtin.{token}"
        wanted.append(token)
    wanted = sorted(dict.fromkeys(wanted), key=str.casefold)
    available = set(discovered)
    missing = [m for m in wanted if m not in available]
    if missing:
        print(f"[WARN] 未找到策略: {', '.join(missing)}")
    return [m for m in wanted if m in available]


def run_one(module: str) -> StrategyResult:
    t0 = time.time()
    out_root = prepare_env(module, BASE_OUTPUT)
    clear_timing_cache()

    cfg = get_config(reload=True)
    run_id = create_run_id()
    store = create_store()
    output_root = Path(cfg.paths.signal_data).parent
    run_meta_dir = output_root / "run_meta"
    logger = get_run_logger(run_id, output_root / "logs")

    try:
        policy = get_execution_policy(cfg)
        logger.info(
            "execution_policy buy_timing=%s sell_timing=%s shift_t1_sell=%s allow_intraday=%s",
            policy.buy_timing,
            policy.sell_timing,
            policy.shift_t1_sell,
            policy.allow_intraday,
        )
    except Exception as e:
        logger.warning("execution_policy_invalid error=%s", e)

    errors, warnings = validate_config(cfg)
    for msg in warnings:
        print(f"[WARN] {msg}")
        logger.warning("config_warning: %s", msg)
    if errors:
        for msg in errors:
            print(f"[ERROR] {msg}")
            logger.error("config_error: %s", msg)
        return StrategyResult(
            module=module,
            status="config_failed",
            duration=time.time() - t0,
            output_dir=out_root,
            error="; ".join(errors),
        )

    if cfg.run.clear_all_tables:
        print("[WARN] CLEAR_ALL_TABLES 已被禁用以保护数据目录")
    elif cfg.run.clear_outputs:
        print("开始清理输出目录...")
        clear_output_files(cfg, store=store)

    try:
        strategy = load_strategy(cfg.strategy.module)
        set_strategy_module(strategy)
        print(f"[STRATEGY] 已加载策略: {strategy}")
    except Exception as e:
        logger.exception("strategy_load_failed module=%s", cfg.strategy.module)
        return StrategyResult(
            module=module,
            status="load_failed",
            duration=time.time() - t0,
            output_dir=out_root,
            error=str(e),
        )

    spec = get_strategy_spec(reload=True)
    meta = build_run_metadata(
        cfg,
        run_id=run_id,
        start_time=cfg.backtest.start_time,
        end_time=cfg.backtest.end_time,
        fast_pipeline=cfg.run.fast_pipeline,
        strategy_module=module,
        strategy_meta=spec,
        extra={"status": "running"},
    )
    write_run_metadata(run_meta_dir, meta, filename=f"{run_id}.json")

    try:
        merged_df = run_portfolio_backtest(
            cfg.backtest.start_time,
            cfg.backtest.end_time,
            trade_func=strategy.trade_function,
            fast_pipeline=cfg.run.fast_pipeline,
            logger=logger,
            run_id=run_id,
            store=store,
        )
    except Exception as e:
        meta["extra"]["status"] = "failed"
        meta["extra"]["reason"] = f"run_portfolio_backtest: {e}"
        meta["duration_sec"] = float(time.time() - t0)
        write_run_metadata(run_meta_dir, meta, filename=f"{run_id}.json")
        return StrategyResult(
            module=module,
            status="failed",
            duration=time.time() - t0,
            output_dir=out_root,
            error=str(e),
        )

    cum_return = None
    max_dd = None
    if merged_df is not None and not merged_df.empty and "sum_net_value" in merged_df.columns:
        final_net_value = float(merged_df["sum_net_value"].iloc[-1])
        cum_return = final_net_value - 1
        max_dd = float(compute_max_drawdown(merged_df["sum_net_value"]))
        print(f"累计收益率: {cum_return * 100:.2f}%")
        print(f"最大回撤: {max_dd * 100:.2f}%")
        meta["result"] = {
            "final_net_value": final_net_value,
            "cum_return": cum_return,
            "max_drawdown": max_dd,
        }
    else:
        print("本次回测未产生净值序列")

    meta["duration_sec"] = float(time.time() - t0)
    meta["extra"]["status"] = "completed" if cum_return is not None else "no_signal"
    write_run_metadata(run_meta_dir, meta, filename=f"{run_id}.json")
    clear_memory_outputs(store=store)

    return StrategyResult(
        module=module,
        status="completed" if cum_return is not None else "no_signal",
        duration=time.time() - t0,
        output_dir=out_root,
        cum_return=cum_return,
        max_drawdown=max_dd,
    )


def main() -> int:
    discovered = discover_builtin_modules()
    targets = _select_targets(sys.argv[1:], discovered)
    if not targets:
        print("未找到可回测的策略模块")
        return 1

    print(f"待回测策略（按名称排序）: {', '.join(targets)}")

    results: List[StrategyResult] = []
    for module in targets:
        print("\n" + "=" * 50)
        print(f"[RUN] {module}")
        res = run_one(module)
        results.append(res)

    print("\n" + "=" * 50)
    print("汇总结果:")
    for res in results:
        line = f"{res.module}: {res.status}, time={res.duration:.1f}s, output={res.output_dir}"
        if res.cum_return is not None:
            line += f", return={res.cum_return * 100:.2f}%"
        if res.max_drawdown is not None:
            line += f", max_dd={res.max_drawdown * 100:.2f}%"
        if res.error:
            line += f", error={res.error}"
        print(line)
    return 0 if all(r.status in {"completed", "no_signal"} for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
