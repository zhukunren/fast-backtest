"""
多策略顺序回测入口：默认运行 strategies/builtin，可通过参数指定目录。
"""
from __future__ import annotations

import os
import sys
import time
import csv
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


# ===== 用户配置区域 =====
# 修改下面的目录路径来指定批量回测的策略目录
BACKTEST_STRATEGY_DIR = ROOT / "strategies" / "generated"
# 其他常用目录：
# BACKTEST_STRATEGY_DIR = ROOT / "strategies" / "custom"
# ===== 配置区域结束 =====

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


def _discover_strategy_files(strategy_dir: Path) -> List[Path]:
    files: List[Path] = []
    if not strategy_dir.is_dir():
        return files
    for path in sorted(strategy_dir.glob("*.py"), key=lambda p: p.name.casefold()):
        stem = path.stem
        if stem in {"__init__", "common"} or stem.startswith("__"):
            continue
        files.append(path)
    return files


def discover_builtin_modules() -> List[str]:
    builtin_dir = BACKTEST_STRATEGY_DIR
    modules: List[str] = []
    for path in _discover_strategy_files(builtin_dir):
        modules.append(f"strategies.generated.{path.stem}")
    return modules


def _module_slug(module: str) -> str:
    p = Path(module)
    if p.suffix and p.exists():
        return p.stem
    return module.split(".")[-1]


def prepare_env(module: str, base_output: Path) -> Path:
    slug = _module_slug(module)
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


def _select_targets_in_dir(argv: Iterable[str], strategy_dir: Path, discovered: List[Path]) -> List[str]:
    if not argv:
        return [str(p) for p in discovered]
    wanted: List[str] = []
    for raw in argv:
        token = raw.strip()
        if not token:
            continue
        p = Path(token)
        if p.exists() and p.is_file():
            wanted.append(str(p))
            continue
        match = None
        for cand in discovered:
            if cand.name == token or cand.stem == token or cand.name.casefold() == token.casefold():
                match = cand
                break
        if match is not None:
            wanted.append(str(match))
            continue
        if not token.lower().endswith(".py"):
            cand = strategy_dir / f"{token}.py"
            if cand.exists():
                wanted.append(str(cand))
                continue
        wanted.append(token)
    wanted = sorted(dict.fromkeys(wanted), key=str.casefold)
    available = {str(p) for p in discovered}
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


def _write_summary_csv(results: List[StrategyResult], output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "summary.csv"
    fieldnames = [
        "module",
        "status",
        "duration_sec",
        "output_dir",
        "cum_return",
        "max_drawdown",
        "error",
    ]
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for res in results:
            writer.writerow(
                {
                    "module": res.module,
                    "status": res.status,
                    "duration_sec": round(res.duration, 6),
                    "output_dir": str(res.output_dir),
                    "cum_return": "" if res.cum_return is None else res.cum_return,
                    "max_drawdown": "" if res.max_drawdown is None else res.max_drawdown,
                    "error": "" if not res.error else res.error,
                }
            )
    return path


def _parse_strategy_dir(argv: List[str]) -> tuple[Optional[Path], List[str]]:
    args = list(argv)
    strategy_dir: Optional[Path] = None
    if "--dir" in args:
        i = args.index("--dir")
        if i + 1 < len(args):
            strategy_dir = Path(args[i + 1])
            del args[i : i + 2]
    elif "--path" in args:
        i = args.index("--path")
        if i + 1 < len(args):
            strategy_dir = Path(args[i + 1])
            del args[i : i + 2]
    elif args:
        p = Path(args[0])
        if p.exists() and p.is_dir():
            strategy_dir = p
            del args[0]
    env_dir = os.environ.get("STRATEGY_DIR", "").strip()
    if strategy_dir is None and env_dir:
        strategy_dir = Path(env_dir)
    return strategy_dir, args


def main() -> int:
    strategy_dir, rest_args = _parse_strategy_dir(sys.argv[1:])
    if strategy_dir is not None:
        discovered_files = _discover_strategy_files(strategy_dir)
        targets = _select_targets_in_dir(rest_args, strategy_dir, discovered_files)
    else:
        discovered = discover_builtin_modules()
        targets = _select_targets(rest_args, discovered)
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
    summary_path = _write_summary_csv(results, BASE_OUTPUT)
    print(f"汇总CSV已写入: {summary_path}")
    return 0 if all(r.status in {"completed", "no_signal"} for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
