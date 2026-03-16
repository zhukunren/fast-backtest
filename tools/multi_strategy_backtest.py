"""
多策略顺序回测入口：默认运行 strategies/builtin，可通过参数指定目录。
"""
from __future__ import annotations

import csv
import os
import shutil
import sys
import time
from contextlib import redirect_stdout
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Iterable, List, Optional

from tqdm import tqdm

ROOT = Path(__file__).resolve().parents[1]
# 将仓库根目录加入 sys.path，确保脚本直接运行时可以找到 config 等模块
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 批量脚本默认只保留最终汇总 CSV，关闭中间落盘和控制台噪音
os.environ["CLEAR_ALL_TABLES"] = "0"
os.environ["CLEAR_OUTPUTS"] = "0"
os.environ["PLOT_NET_VALUE"] = "0"
os.environ["RUN_QUIET"] = "1"
os.environ["RUN_META_GIT"] = "0"
os.environ["DATA_MANIFEST_WRITE"] = "0"
os.environ["FAST_PIPELINE"] = "1"

from config import get_config
from data import compute_trade_date_offset
from data.shared_price_cache import SharedPriceFrameCache
from backtest.engine_batch import resolve_backtest_stock_codes
from core.config_validator import validate_config
from core.execution_policy import get_execution_policy
from core.global_store import clear_memory_outputs, create_store
from core.strategy_spec import get_strategy_runtime_specs
from backtest.portfolio_runner import run_portfolio_backtest_result
from strategies import load_strategy
from strategies.strategy_utils import clear_timing_cache


# ===== 用户配置区域 =====
# 修改下面的目录路径来指定批量回测的策略目录
BACKTEST_STRATEGY_DIR = ROOT / "strategies" / "generated"
# 其他常用目录：
# BACKTEST_STRATEGY_DIR = ROOT / "strategies" / "custom"
# ===== 配置区域结束 =====

BASE_OUTPUT = ROOT / "output" / "multi_strategy"
BATCH_WORKDIR = BASE_OUTPUT / "_work"
SUMMARY_FIELDNAMES = [
    "module",
    "status",
    "duration_sec",
    "cum_return",
    "max_drawdown",
    "win_rate",
    "error",
]


@dataclass
class StrategyResult:
    module: str
    status: str
    duration: float
    output_dir: Path
    cum_return: Optional[float] = None
    max_drawdown: Optional[float] = None
    win_rate: Optional[float] = None
    error: Optional[str] = None


@dataclass(frozen=True)
class BatchSessionPlan:
    stock_code_list: tuple[str, ...]
    start_time_read: str
    end_time_read: str
    preload_prices: bool


def _result_to_summary_row(res: StrategyResult) -> dict[str, object]:
    return {
        "module": res.module,
        "status": res.status,
        "duration_sec": round(res.duration, 6),
        "cum_return": "" if res.cum_return is None else res.cum_return,
        "max_drawdown": "" if res.max_drawdown is None else res.max_drawdown,
        "win_rate": "" if res.win_rate is None else res.win_rate,
        "error": "" if not res.error else res.error,
    }


def _init_summary_csv(output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "summary.csv"
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=SUMMARY_FIELDNAMES)
        writer.writeheader()
    return path


def _append_summary_csv_row(path: Path, result: StrategyResult) -> None:
    with path.open("a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=SUMMARY_FIELDNAMES)
        writer.writerow(_result_to_summary_row(result))


def _bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return str(raw).strip().lower() not in {"0", "false", "no", "off", ""}


def _resolve_preload_window(cfg) -> tuple[str, str]:
    start_time = str(cfg.backtest.start_time)
    end_time = str(cfg.backtest.end_time)
    offset_days = int(getattr(cfg.backtest, "offset_days", 0) or 0)
    if offset_days <= 0:
        return start_time, end_time
    start_time_read, end_time_read = compute_trade_date_offset(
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
    return start_time_read, end_time_read


def _build_batch_session_plan(cfg, *, target_count: int) -> BatchSessionPlan:
    stock_code_list = tuple(resolve_backtest_stock_codes(cfg=cfg))
    start_time_read, end_time_read = _resolve_preload_window(cfg)
    preload_prices = _bool_env("MULTI_STRATEGY_PRELOAD", True)
    return BatchSessionPlan(
        stock_code_list=stock_code_list,
        start_time_read=start_time_read,
        end_time_read=end_time_read,
        preload_prices=preload_prices,
    )


def _load_price_cache(plan: BatchSessionPlan, *, cfg) -> SharedPriceFrameCache | None:
    if not plan.preload_prices or not plan.stock_code_list:
        return None
    return SharedPriceFrameCache.from_mysql(
        plan.stock_code_list,
        start_date=plan.start_time_read,
        end_date=plan.end_time_read,
        cfg=cfg,
        allow_missing=True,
        progress_desc="Preload",
        show_progress=True,
    )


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


def _remove_path(path: Path) -> None:
    try:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    except FileNotFoundError:
        return


def _cleanup_output_root(output_dir: Path, *, keep_names: Iterable[str] = ()) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    keep = {str(name).casefold() for name in keep_names}
    for child_name in sorted(os.listdir(output_dir), key=str.casefold):
        if child_name.casefold() in keep:
            continue
        _remove_path(output_dir / child_name)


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
        "CLEAR_OUTPUTS": "0",
        "CLEAR_ALL_TABLES": "0",
        "PLOT_NET_VALUE": "0",
        "RUN_QUIET": "1",
        "RUN_META_GIT": "0",
        "DATA_MANIFEST_WRITE": "0",
        "FAST_PIPELINE": "1",
    }
    for k, v in env_map.items():
        os.environ[k] = str(v)
    os.environ.pop("LOCAL_DATA_DIR", None)
    os.environ.pop("SAMPLE_DATA_DIR", None)
    out_root.mkdir(parents=True, exist_ok=True)
    return out_root


def _build_strategy_cfg(base_cfg, *, module: str, out_root: Path):
    return replace(
        base_cfg,
        strategy=replace(base_cfg.strategy, module=module),
        paths=replace(
            base_cfg.paths,
            data_root=out_root,
            signal_data=out_root / "signal_data",
            stock_data=out_root / "stock_data",
            trade_data=out_root / "trade_data",
            return_date=out_root / "return_date",
            return_date_with_returns=out_root / "return_date_with_returns",
            net_value_unique_date=out_root / "net_value_unique_date",
        ),
    )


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


def run_one(
    module: str,
    *,
    base_cfg=None,
    base_execution_policy=None,
    price_cache: object | None = None,
    stock_code_list: tuple[str, ...] | None = None,
    quiet_console: bool = False,
) -> StrategyResult:
    _ = quiet_console
    t0 = time.time()
    out_root = prepare_env(module, BATCH_WORKDIR)
    clear_timing_cache()

    store = create_store()
    try:
        with open(os.devnull, "w", encoding="utf-8") as devnull, redirect_stdout(devnull):
            if base_cfg is None:
                cfg = get_config(reload=True)
                policy = None
                try:
                    policy = get_execution_policy(cfg)
                except Exception:
                    policy = None

                errors, _warnings = validate_config(cfg)
                if errors:
                    return StrategyResult(
                        module=module,
                        status="config_failed",
                        duration=time.time() - t0,
                        output_dir=out_root,
                        error="; ".join(errors),
                    )
            else:
                cfg = _build_strategy_cfg(base_cfg, module=module, out_root=out_root)
                policy = base_execution_policy if base_execution_policy is not None else get_execution_policy(cfg)

            try:
                strategy = load_strategy(module)
            except Exception as e:
                return StrategyResult(
                    module=module,
                    status="load_failed",
                    duration=time.time() - t0,
                    output_dir=out_root,
                    error=str(e),
                )

            spec, risk_cfg = get_strategy_runtime_specs(module=strategy)

            try:
                result = run_portfolio_backtest_result(
                    cfg.backtest.start_time,
                    cfg.backtest.end_time,
                    trade_func=strategy.trade_function,
                    store=store,
                    cfg=cfg,
                    spec=spec,
                    execution_policy=policy,
                    risk_cfg=risk_cfg,
                    price_cache=price_cache,
                    stock_code_list=stock_code_list,
                    strategy=strategy,
                )
            except Exception as e:
                return StrategyResult(
                    module=module,
                    status="failed",
                    duration=time.time() - t0,
                    output_dir=out_root,
                    error=str(e),
                )

            cum_return = None if result.final_net_value is None else float(result.final_net_value - 1.0)
            max_dd = None if result.max_drawdown is None else float(result.max_drawdown)
            win_rate = None
            if int(result.actual_segment_trade_count or 0) > 0:
                win_rate = float(result.actual_segment_win_rate)

            return StrategyResult(
                module=module,
                status="completed" if cum_return is not None else "no_signal",
                duration=time.time() - t0,
                output_dir=out_root,
                cum_return=cum_return,
                max_drawdown=max_dd,
                win_rate=win_rate,
            )
    finally:
        clear_memory_outputs(store=store)
        _remove_path(out_root)


def _write_summary_csv(results: List[StrategyResult], output_dir: Path) -> Path:
    path = _init_summary_csv(output_dir)
    for res in results:
        _append_summary_csv_row(path, res)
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

    _cleanup_output_root(BASE_OUTPUT)
    os.environ.pop("LOCAL_DATA_DIR", None)
    os.environ.pop("SAMPLE_DATA_DIR", None)
    base_cfg = get_config(reload=True)
    base_errors, _warnings = validate_config(base_cfg)
    base_execution_policy = None
    if not base_errors:
        try:
            base_execution_policy = get_execution_policy(base_cfg)
        except Exception as exc:
            base_errors = [str(exc)]
    plan = _build_batch_session_plan(base_cfg, target_count=len(targets))
    results: List[StrategyResult] = []
    price_cache: SharedPriceFrameCache | None = None
    summary_path = _init_summary_csv(BASE_OUTPUT)
    try:
        if base_errors:
            results = [
                StrategyResult(
                    module=module,
                    status="config_failed",
                    duration=0.0,
                    output_dir=BATCH_WORKDIR / _module_slug(module),
                    error="; ".join(base_errors),
                )
                for module in targets
            ]
            summary_path = _write_summary_csv(results, BASE_OUTPUT)
            _cleanup_output_root(BASE_OUTPUT, keep_names={"summary.csv"})
            print(summary_path)
            return 1

        price_cache = _load_price_cache(plan, cfg=base_cfg)
        with tqdm(targets, desc="Strategies", unit="strategy", dynamic_ncols=True) as progress:
            for module in progress:
                res = run_one(
                    module,
                    base_cfg=base_cfg,
                    base_execution_policy=base_execution_policy,
                    price_cache=price_cache,
                    stock_code_list=plan.stock_code_list,
                    quiet_console=True,
                )
                results.append(res)
                _append_summary_csv_row(summary_path, res)
                progress.set_postfix_str(f"{_module_slug(module)}:{res.status}")
        _cleanup_output_root(BASE_OUTPUT, keep_names={"summary.csv"})
        print(summary_path)
        return 0 if all(r.status in {"completed", "no_signal"} for r in results) else 1
    finally:
        if price_cache is not None:
            price_cache.cleanup()
        _remove_path(BATCH_WORKDIR)


if __name__ == "__main__":
    raise SystemExit(main())
