"""用途:
- 批量顺序回测多个策略模块，并把结果汇总到 `summary.csv`。
- 默认扫描 `strategy_library/generated`，并尽量复用价格缓存以降低批量回测开销。

用法:
- 回测默认目录：`python tools/multi_strategy_backtest.py`
- 指定目录并保留中间产物：`python tools/multi_strategy_backtest.py --dir strategy_library/custom --keep-artifacts`
- 指定输出目录：`python tools/multi_strategy_backtest.py --output-dir output/tools/multi_strategy/manual`"""
from __future__ import annotations

import argparse
import csv
import os
import shutil
import sys
import time
from contextlib import contextmanager, redirect_stdout
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Iterable, List, Optional, TextIO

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
os.environ["DATA_MANIFEST_WRITE"] = "0"
os.environ["FAST_PIPELINE"] = "1"

import config.app_config as app_config_module
from config import get_config
from data import compute_trade_date_offset
from data.shared_price_preload import build_shared_price_frame_cache_from_mysql
from backtest.engine_batch import resolve_backtest_stock_codes
from core.config_validator import validate_config
from core.exceptions import ConfigurationError, DataSourceError, DataValidationError, PriceDataError
from core.execution_policy import get_execution_policy
from core.logging import get_run_logger
from core.caching.shared_price_cache import SharedPriceFrameCache
from core.caching.runtime_cache import clear_runtime_cache, create_runtime_cache
from runtime_lifecycle.reset import reset_runtime_state
from core.run_metadata import _git_snapshot, build_run_metadata, create_run_id, write_run_metadata
from core.strategy_spec import get_strategy_runtime_specs
from backtest.engine_batch_worker import _suppress_strategy_module_warnings
from backtest.orchestration import run_backtest
from backtest.result import CurvePayload
from strategies import load_strategy


# ===== 用户配置区域 =====
# 修改下面的目录路径来指定批量回测的策略目录
BACKTEST_STRATEGY_DIR = ROOT / "strategy_library" / "generated"
# 其他常用目录：
# BACKTEST_STRATEGY_DIR = ROOT / "strategy_library" / "custom"
# ===== 配置区域结束 =====

DEFAULT_BASE_OUTPUT = ROOT / "output" / "tools" / "multi_strategy"
SUMMARY_FIELDNAMES = [
    "module",
    "status",
    "duration_sec",
    "engine",
    "transaction_cost_enabled",
    "cum_return",
    "max_drawdown",
    "final_net_value",
    "trade_count",
    "win_rate",
    "git_commit",
    "git_dirty",
    "run_id",
    "run_meta_path",
    "output_dir",
    "error",
]


@dataclass
class StrategyResult:
    module: str
    status: str
    duration: float
    output_dir: Path
    engine: Optional[str] = None
    transaction_cost_enabled: Optional[bool] = None
    cum_return: Optional[float] = None
    max_drawdown: Optional[float] = None
    final_net_value: Optional[float] = None
    trade_count: Optional[int] = None
    win_rate: Optional[float] = None
    git_commit: Optional[str] = None
    git_dirty: Optional[bool] = None
    run_id: Optional[str] = None
    run_meta_path: Optional[Path] = None
    error: Optional[str] = None


@dataclass(frozen=True)
class BatchSessionPlan:
    stock_code_list: tuple[str, ...]
    start_time_read: str
    end_time_read: str
    preload_prices: bool


@dataclass(frozen=True)
class BatchRuntimeOptions:
    write_run_metadata: bool
    write_running_metadata: bool
    write_logs: bool
    git_snapshot: dict[str, Any] | None


@dataclass(frozen=True)
class BatchCliOptions:
    output_dir: Path
    keep_artifacts: bool
    strategy_dir: Path | None
    targets: tuple[str, ...]


class _NullLogger:
    __slots__ = ()

    handlers: tuple[()] = ()
    name = "null"
    propagate = False

    @staticmethod
    def _noop(*_args: object, **_kwargs: object) -> None:
        return None

    debug = _noop
    info = _noop
    warning = _noop
    error = _noop
    exception = _noop
    critical = _noop

    def __getattr__(self, _name: str):
        return self._noop


_NULL_LOGGER = _NullLogger()
_CLEANABLE_OUTPUT_NAMES = {"summary.csv", "_work", "artifacts", "run_meta", "logs"}
_REPO_RELATIVE_PATH_PREFIXES = {
    "config",
    "data",
    "docs",
    "output",
    "projects",
    "strategies",
    "strategy_library",
    "tests",
    "tools",
}


@contextmanager
def _config_cache_scope(cfg) -> Iterable[None]:
    with app_config_module.config_cache_scope(cfg):
        yield


class SummaryCsvWriter:
    def __init__(self, output_dir: Path) -> None:
        self.output_dir = Path(output_dir)
        self.path = self.output_dir / "summary.csv"
        self._handle: TextIO | None = None
        self._writer = None

    def __enter__(self) -> "SummaryCsvWriter":
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._handle = self.path.open("w", newline="", encoding="utf-8-sig")
        self._writer = csv.DictWriter(self._handle, fieldnames=SUMMARY_FIELDNAMES)
        self._writer.writeheader()
        self._handle.flush()
        return self

    def write(self, result: StrategyResult) -> None:
        if self._handle is None or self._writer is None:
            raise RuntimeError("summary writer is not open")
        self._writer.writerow(_result_to_summary_row(result))
        self._handle.flush()

    def write_many(self, results: Iterable[StrategyResult]) -> None:
        for result in results:
            self.write(result)

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._handle is not None:
            self._handle.close()
        self._handle = None
        self._writer = None


def _result_to_summary_row(res: StrategyResult) -> dict[str, object]:
    return {
        "module": res.module,
        "status": res.status,
        "duration_sec": round(res.duration, 6),
        "engine": "" if not res.engine else res.engine,
        "transaction_cost_enabled": "" if res.transaction_cost_enabled is None else int(bool(res.transaction_cost_enabled)),
        "cum_return": "" if res.cum_return is None else res.cum_return,
        "max_drawdown": "" if res.max_drawdown is None else res.max_drawdown,
        "final_net_value": "" if res.final_net_value is None else res.final_net_value,
        "trade_count": "" if res.trade_count is None else res.trade_count,
        "win_rate": "" if res.win_rate is None else res.win_rate,
        "git_commit": "" if not res.git_commit else res.git_commit,
        "git_dirty": "" if res.git_dirty is None else int(bool(res.git_dirty)),
        "run_id": "" if not res.run_id else res.run_id,
        "run_meta_path": "" if res.run_meta_path is None else str(res.run_meta_path),
        "output_dir": str(res.output_dir),
        "error": "" if not res.error else res.error,
    }


def _bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return str(raw).strip().lower() not in {"0", "false", "no", "off", ""}


def _should_collect_batch_git_snapshot() -> bool:
    raw = str(os.environ.get("RUN_META_LEVEL") or "").strip().lower()
    default = raw not in {"min", "minimal", "lite"}
    return _bool_env("RUN_META_GIT", default)


def _build_batch_runtime_options(cfg, *, keep_artifacts: bool) -> BatchRuntimeOptions:
    write_run_metadata = bool(keep_artifacts)
    write_logs = bool(keep_artifacts)
    write_running_metadata = write_run_metadata and _bool_env("MULTI_STRATEGY_WRITE_RUNNING_META", False)
    git_snapshot = None
    if _should_collect_batch_git_snapshot():
        git_snapshot = _git_snapshot(Path(cfg.paths.repo_root))
    return BatchRuntimeOptions(
        write_run_metadata=write_run_metadata,
        write_running_metadata=write_running_metadata,
        write_logs=write_logs,
        git_snapshot=git_snapshot,
    )


def _looks_repo_relative(path: Path) -> bool:
    return bool(path.parts) and path.parts[0].casefold() in _REPO_RELATIVE_PATH_PREFIXES


def _resolve_cli_path(path: str | Path) -> Path:
    candidate = Path(path).expanduser()
    if candidate.is_absolute():
        return candidate
    if candidate.exists():
        return candidate
    repo_candidate = ROOT / candidate
    if repo_candidate.exists() or _looks_repo_relative(candidate):
        return repo_candidate
    return candidate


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
    try:
        cache = build_shared_price_frame_cache_from_mysql(
            plan.stock_code_list,
            start_date=plan.start_time_read,
            end_date=plan.end_time_read,
            cfg=cfg,
            allow_missing=True,
            progress_desc="Preload",
            show_progress=True,
        )
    except (ConfigurationError, DataSourceError, DataValidationError, OSError, PriceDataError) as exc:
        print(f"[WARN] 批量预加载行情失败，已回退逐股读取: {exc}", file=sys.stderr)
        return None
    if len(cache) <= 0:
        cache.cleanup()
        print("[WARN] 批量预加载未读取到行情，已回退逐股读取。", file=sys.stderr)
        return None
    return cache


def _discover_strategy_files(strategy_dir: Path) -> List[Path]:
    files: List[Path] = []
    if not strategy_dir.is_dir():
        return files
    for path in sorted(strategy_dir.glob("*.py"), key=lambda p: p.name.casefold()):
        stem = path.stem
        if stem in {"__init__", "common"} or stem.startswith("_"):
            continue
        files.append(path)
    return files


def discover_builtin_modules() -> List[str]:
    builtin_dir = BACKTEST_STRATEGY_DIR
    modules: List[str] = []
    for path in _discover_strategy_files(builtin_dir):
        module = _path_to_module(path)
        if module is not None:
            modules.append(module)
    return modules


def _module_slug(module: str) -> str:
    p = Path(module)
    if p.suffix and p.exists():
        return p.stem
    return module.split(".")[-1]


def _path_to_module(path: Path) -> str | None:
    try:
        resolved = path.resolve()
        rel = resolved.relative_to(ROOT.resolve())
    except Exception:
        return None
    if rel.suffix.lower() != ".py":
        return None
    return ".".join(rel.with_suffix("").parts)


def _normalize_strategy_target(raw: str | Path) -> str:
    path = Path(raw)
    if path.suffix.lower() == ".py":
        path = _resolve_cli_path(path)
        module = _path_to_module(path)
        if module:
            return module
    return str(raw)


def _module_matches_token(module: str, token: str) -> bool:
    token = str(token).strip()
    if not token:
        return False
    module_cf = module.casefold()
    token_cf = token.casefold()
    if module_cf == token_cf:
        return True
    stem = module.rsplit(".", 1)[-1]
    stem_cf = stem.casefold()
    if token_cf in {stem_cf, f"{stem_cf}.py"}:
        return True
    return "." in token and module_cf.endswith(f".{token_cf}")


def _remove_path(path: Path) -> None:
    try:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    except FileNotFoundError:
        return


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def _output_dir_has_multi_strategy_hint(path: Path) -> bool:
    return any("multi_strategy" in part.casefold() for part in path.parts)


def _validate_batch_output_dir(output_dir: Path) -> Path:
    resolved = Path(output_dir).expanduser().resolve()
    root = ROOT.resolve()
    root_output = (ROOT / "output").resolve()
    cwd = Path.cwd().resolve()
    dangerous = {
        root,
        root / "tools",
        cwd,
        Path.home().resolve(),
    }
    if resolved.parent == resolved or resolved in dangerous:
        raise ValueError(f"拒绝清理危险输出目录: {resolved}")
    if not resolved.exists():
        return resolved
    if not resolved.is_dir():
        raise ValueError(f"输出路径不是目录: {resolved}")
    if not any(resolved.iterdir()):
        return resolved
    if _is_relative_to(resolved, root_output) or _output_dir_has_multi_strategy_hint(resolved):
        return resolved
    raise ValueError(
        f"拒绝清理疑似非批量回测输出目录: {resolved}。"
        "请使用 output/tools/multi_strategy 下的目录，或目录名包含 multi_strategy。"
    )


def _cleanup_output_root(output_dir: Path, *, keep_names: Iterable[str] = ()) -> None:
    _validate_batch_output_dir(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    keep = {str(name).casefold() for name in keep_names}
    for child_name in sorted(os.listdir(output_dir), key=str.casefold):
        if child_name.casefold() in keep:
            continue
        if child_name.casefold() not in _CLEANABLE_OUTPUT_NAMES:
            continue
        _remove_path(output_dir / child_name)


def _default_work_output(output_dir: Path, *, keep_artifacts: bool) -> Path:
    return output_dir / ("artifacts" if keep_artifacts else "_work")


def _metadata_output_root(base_output: Path, *, cleanup_output: bool) -> Path:
    if not cleanup_output:
        return base_output
    if base_output.name.casefold() == "_work":
        return base_output.parent
    return base_output


def _batch_keep_names(*, keep_artifacts: bool) -> set[str]:
    names = {"summary.csv"}
    if keep_artifacts:
        names.update({"artifacts", "run_meta", "logs"})
    return names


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
    missing = []
    for raw in argv:
        token = raw.strip()
        if not token:
            continue
        matches = [module for module in discovered if _module_matches_token(module, token)]
        if matches:
            wanted.extend(matches)
        else:
            missing.append(token)
    wanted = sorted(dict.fromkeys(wanted), key=str.casefold)
    if missing:
        print(f"[WARN] 未找到策略: {', '.join(missing)}")
    return wanted


def _select_targets_in_dir(argv: Iterable[str], strategy_dir: Path, discovered: List[Path]) -> List[str]:
    if not argv:
        return [_normalize_strategy_target(p) for p in discovered]
    wanted: List[str] = []
    for raw in argv:
        token = raw.strip()
        if not token:
            continue
        p = _resolve_cli_path(token)
        if p.exists() and p.is_file():
            wanted.append(_normalize_strategy_target(p))
            continue
        match = None
        for cand in discovered:
            if (
                cand.name == token
                or cand.stem == token
                or cand.name.casefold() == token.casefold()
                or cand.stem.casefold() == token.casefold()
            ):
                match = cand
                break
        if match is not None:
            wanted.append(_normalize_strategy_target(match))
            continue
        if not token.lower().endswith(".py"):
            cand = strategy_dir / f"{token}.py"
            if cand.exists():
                wanted.append(_normalize_strategy_target(cand))
                continue
        wanted.append(token)
    wanted = sorted(dict.fromkeys(wanted), key=str.casefold)
    available = {_normalize_strategy_target(p) for p in discovered}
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
    base_output: Path | None = None,
    cleanup_output: bool = True,
    runtime_options: BatchRuntimeOptions | None = None,
) -> StrategyResult:
    _ = quiet_console
    t0 = time.time()
    base_output = Path(base_output or _default_work_output(DEFAULT_BASE_OUTPUT, keep_artifacts=False))
    out_root = prepare_env(module, base_output)
    runtime_options = runtime_options or BatchRuntimeOptions(
        write_run_metadata=not cleanup_output,
        write_running_metadata=False,
        write_logs=not cleanup_output,
        git_snapshot=None,
    )
    stable_output = _metadata_output_root(base_output, cleanup_output=cleanup_output)

    runtime_cache = create_runtime_cache()
    cfg = None
    policy = None
    meta = None
    run_id = create_run_id()
    run_meta_path: Path | None = None
    run_meta_dir = stable_output / "run_meta"
    git_snapshot = runtime_options.git_snapshot

    def _write_metadata(
        *,
        strategy_meta=None,
        risk_cfg=None,
        extra: dict[str, Any] | None = None,
        result_payload: dict[str, Any] | None = None,
        duration_sec: float | None = None,
    ) -> dict[str, Any] | None:
        nonlocal run_meta_path
        if not runtime_options.write_run_metadata or cfg is None:
            return None
        payload = build_run_metadata(
            cfg,
            run_id=run_id,
            start_time=cfg.backtest.start_time,
            end_time=cfg.backtest.end_time,
            fast_pipeline=cfg.run.fast_pipeline,
            strategy_module=module,
            strategy_meta=strategy_meta,
            execution_policy=policy,
            risk_cfg=risk_cfg,
            extra=extra,
            git_snapshot=git_snapshot,
        )
        if result_payload is not None:
            payload["result"] = result_payload
        if duration_sec is not None:
            payload["duration_sec"] = float(duration_sec)
        run_meta_path = write_run_metadata(run_meta_dir, payload, filename=f"{run_id}.json")
        return payload

    def _strategy_result(
        *,
        status: str,
        duration: float,
        error: str | None = None,
        cum_return: float | None = None,
        max_drawdown: float | None = None,
        final_net_value: float | None = None,
        trade_count: int | None = None,
        win_rate: float | None = None,
    ) -> StrategyResult:
        git_info = (meta.get("git") if isinstance(meta, dict) else None) or git_snapshot or {}
        git_commit = str(git_info.get("commit") or "") or None
        return StrategyResult(
            module=module,
            status=status,
            duration=duration,
            output_dir=out_root,
            engine=str(getattr(cfg.portfolio, "engine", "") or "") if cfg is not None else None,
            transaction_cost_enabled=bool(getattr(cfg.transaction_cost, "enable", False)) if cfg is not None else None,
            cum_return=cum_return,
            max_drawdown=max_drawdown,
            final_net_value=final_net_value,
            trade_count=trade_count,
            win_rate=win_rate,
            git_commit=git_commit,
            git_dirty=git_info.get("dirty"),
            run_id=run_id,
            run_meta_path=run_meta_path,
            error=error,
        )

    try:
        with open(os.devnull, "w", encoding="utf-8") as devnull, redirect_stdout(devnull):
            if base_cfg is None:
                cfg = get_config(reload=True)
                try:
                    policy = get_execution_policy(cfg)
                except Exception:
                    policy = None

                errors, _warnings = validate_config(cfg)
                if errors:
                    meta = _write_metadata(
                        extra={"status": "config_failed", "reason": "config_validation"},
                    )
                    return _strategy_result(
                        status="config_failed",
                        duration=time.time() - t0,
                        error="; ".join(errors),
                    )
            else:
                cfg = _build_strategy_cfg(base_cfg, module=module, out_root=out_root)
                policy = base_execution_policy if base_execution_policy is not None else get_execution_policy(cfg)

            reset_runtime_state(clear_strategy_cache=True)
            with _config_cache_scope(cfg):
                logger = _NULL_LOGGER
                if runtime_options.write_logs:
                    logger = get_run_logger(run_id, stable_output / "logs")

                with _suppress_strategy_module_warnings(module):
                    try:
                        strategy = load_strategy(module)
                    except Exception as e:
                        meta = _write_metadata(
                            extra={"status": "load_failed", "reason": f"load_strategy: {e}"},
                        )
                        return _strategy_result(
                            status="load_failed",
                            duration=time.time() - t0,
                            error=str(e),
                        )

                    try:
                        spec, risk_cfg = get_strategy_runtime_specs(module=strategy)
                    except Exception as e:
                        meta = _write_metadata(
                            extra={"status": "config_failed", "reason": f"get_strategy_runtime_specs: {e}"},
                        )
                        return _strategy_result(
                            status="config_failed",
                            duration=time.time() - t0,
                            error=str(e),
                        )
                    if runtime_options.write_running_metadata:
                        meta = _write_metadata(
                            strategy_meta=spec,
                            risk_cfg=risk_cfg,
                            extra={"status": "running"},
                        )

                    try:
                        result = run_backtest(
                            cfg.backtest.start_time,
                            cfg.backtest.end_time,
                            trade_func=strategy.trade_function,
                            cfg=cfg,
                            spec=spec,
                            execution_policy=policy,
                            risk_cfg=risk_cfg,
                            price_cache=price_cache,
                            stock_code_list=stock_code_list,
                            strategy=strategy,
                            logger=logger,
                            run_id=run_id,
                        )
                    except Exception as e:
                        meta = _write_metadata(
                            strategy_meta=spec,
                            risk_cfg=risk_cfg,
                            extra={"status": "failed", "reason": f"run_backtest: {e}"},
                            duration_sec=time.time() - t0,
                        )
                        return _strategy_result(
                            status="failed",
                            duration=time.time() - t0,
                            error=str(e),
                        )

            payload = result.payload
            metrics = payload.metrics if isinstance(payload, CurvePayload) else None
            final_net_value = metrics.final_net_value if metrics is not None else None
            cum_return = None if final_net_value is None else float(final_net_value - 1.0)
            max_dd = metrics.max_drawdown if metrics is not None else None
            trade_count = int(metrics.actual_segment_trade_count) if metrics is not None else 0
            win_rate = metrics.actual_segment_win_rate if metrics is not None and trade_count > 0 else None
            status = "completed" if cum_return is not None else "no_signal"
            result_payload = {
                "final_net_value": final_net_value,
                "cum_return": cum_return,
                "max_drawdown": max_dd,
                "signal_stock_count": int(result.request.signal_stock_count),
                "actual_segment_trade_count": trade_count,
                "actual_segment_avg_trade_return": (
                    float(metrics.actual_segment_avg_trade_return) if metrics is not None else 0.0
                ),
                "actual_segment_win_rate": (
                    float(metrics.actual_segment_win_rate) if metrics is not None else 0.0
                ),
            }
            meta = _write_metadata(
                strategy_meta=spec,
                risk_cfg=risk_cfg,
                extra={"status": status},
                result_payload=result_payload,
                duration_sec=time.time() - t0,
            )

            return _strategy_result(
                status=status,
                duration=time.time() - t0,
                cum_return=cum_return,
                max_drawdown=max_dd,
                final_net_value=final_net_value,
                trade_count=trade_count,
                win_rate=win_rate,
            )
    finally:
        clear_runtime_cache(runtime_cache=runtime_cache)
        if cleanup_output:
            _remove_path(out_root)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="批量顺序回测多个策略模块，并把结果汇总到 `summary.csv`。",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog=(
            "示例:\n"
            "  python tools/multi_strategy_backtest.py\n"
            "  python tools/multi_strategy_backtest.py --dir strategy_library/custom --keep-artifacts\n"
            "  python tools/multi_strategy_backtest.py --output-dir output/tools/multi_strategy/manual"
        ),
    )
    parser.add_argument(
        "targets",
        nargs="*",
        help="可选：指定要回测的模块名或后缀；如果首个参数是现有目录且未传 `--dir`，会把它视作策略目录。",
    )
    parser.add_argument("--dir", "--path", dest="strategy_dir", default="", help="策略目录；默认使用 `BACKTEST_STRATEGY_DIR` 或环境变量 `STRATEGY_DIR`。")
    parser.add_argument("--output-dir", default="", help="汇总输出目录；默认取环境变量 `MULTI_STRATEGY_OUTPUT_DIR` 或 `output/tools/multi_strategy/`。")
    keep_group = parser.add_mutually_exclusive_group()
    keep_group.add_argument("--keep-artifacts", action="store_true", default=False, help="保留每个策略的中间产物目录。")
    keep_group.add_argument("--no-keep-artifacts", action="store_true", default=False, help="强制清理每个策略的中间产物目录。")
    return parser


def _parse_cli_options(argv: List[str]) -> BatchCliOptions:
    ns = build_arg_parser().parse_args(list(argv))
    output_dir = Path(ns.output_dir) if ns.output_dir else None
    env_dir = os.environ.get("MULTI_STRATEGY_OUTPUT_DIR", "").strip()
    if output_dir is None and env_dir:
        output_dir = Path(env_dir)
    if output_dir is None:
        output_dir = DEFAULT_BASE_OUTPUT

    keep_artifacts = _bool_env("MULTI_STRATEGY_KEEP_ARTIFACTS", False)
    if ns.keep_artifacts:
        keep_artifacts = True
    if ns.no_keep_artifacts:
        keep_artifacts = False

    targets = list(ns.targets or [])
    strategy_dir = Path(ns.strategy_dir) if ns.strategy_dir else None
    if strategy_dir is None and targets:
        first = _resolve_cli_path(targets[0])
        if first.exists() and first.is_dir():
            strategy_dir = first
            targets = targets[1:]

    env_strategy_dir = os.environ.get("STRATEGY_DIR", "").strip()
    if strategy_dir is None and env_strategy_dir:
        strategy_dir = Path(env_strategy_dir)

    return BatchCliOptions(
        output_dir=output_dir,
        keep_artifacts=keep_artifacts,
        strategy_dir=strategy_dir,
        targets=tuple(targets),
    )


def _parse_output_dir(argv: List[str]) -> tuple[Path, List[str]]:
    args = list(argv)
    output_dir: Path | None = None
    for i, arg in enumerate(list(args)):
        if arg == "--output-dir":
            if i + 1 < len(args):
                output_dir = Path(args[i + 1])
                del args[i : i + 2]
            break
        if arg.startswith("--output-dir="):
            output_dir = Path(arg.split("=", 1)[1])
            del args[i]
            break
    env_dir = os.environ.get("MULTI_STRATEGY_OUTPUT_DIR", "").strip()
    if output_dir is None and env_dir:
        output_dir = Path(env_dir)
    if output_dir is None:
        output_dir = DEFAULT_BASE_OUTPUT
    return output_dir, args


def _parse_keep_artifacts(argv: List[str]) -> tuple[bool, List[str]]:
    args = list(argv)
    keep_artifacts = _bool_env("MULTI_STRATEGY_KEEP_ARTIFACTS", False)
    if "--keep-artifacts" in args:
        keep_artifacts = True
        args.remove("--keep-artifacts")
    if "--no-keep-artifacts" in args:
        keep_artifacts = False
        args.remove("--no-keep-artifacts")
    return keep_artifacts, args


def _parse_strategy_dir(argv: List[str]) -> tuple[Optional[Path], List[str]]:
    args = list(argv)
    strategy_dir: Optional[Path] = None
    for flag in ("--dir", "--path"):
        if flag in args:
            i = args.index(flag)
            if i + 1 < len(args):
                strategy_dir = Path(args[i + 1])
                del args[i : i + 2]
            break
        prefix = f"{flag}="
        match = next((i for i, arg in enumerate(args) if arg.startswith(prefix)), None)
        if match is not None:
            strategy_dir = Path(args[match].split("=", 1)[1])
            del args[match]
            break
    if strategy_dir is None and args:
        p = Path(args[0])
        if p.exists() and p.is_dir():
            strategy_dir = p
            del args[0]
    env_dir = os.environ.get("STRATEGY_DIR", "").strip()
    if strategy_dir is None and env_dir:
        strategy_dir = Path(env_dir)
    return strategy_dir, args


def main(argv: Optional[List[str]] = None) -> int:
    args_in = list(sys.argv[1:] if argv is None else argv)
    try:
        cli = _parse_cli_options(args_in)
    except SystemExit as exc:
        return int(exc.code or 0)
    output_dir = _resolve_cli_path(cli.output_dir)
    keep_artifacts = cli.keep_artifacts
    work_output = _default_work_output(output_dir, keep_artifacts=keep_artifacts)
    strategy_dir = None if cli.strategy_dir is None else _resolve_cli_path(cli.strategy_dir)
    rest_args = list(cli.targets)
    if strategy_dir is not None:
        discovered_files = _discover_strategy_files(strategy_dir)
        targets = _select_targets_in_dir(rest_args, strategy_dir, discovered_files)
    else:
        discovered = discover_builtin_modules()
        targets = _select_targets(rest_args, discovered)
    if not targets:
        print("未找到可回测的策略模块")
        return 1

    try:
        _validate_batch_output_dir(output_dir)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    _cleanup_output_root(output_dir, keep_names=_batch_keep_names(keep_artifacts=keep_artifacts))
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
    runtime_options = _build_batch_runtime_options(base_cfg, keep_artifacts=keep_artifacts)
    plan = _build_batch_session_plan(base_cfg, target_count=len(targets))
    results: List[StrategyResult] = []
    price_cache: SharedPriceFrameCache | None = None
    summary_path = output_dir / "summary.csv"
    try:
        with SummaryCsvWriter(output_dir) as summary_writer:
            summary_path = summary_writer.path
            if base_errors:
                results = [
                    StrategyResult(
                        module=module,
                        status="config_failed",
                        duration=0.0,
                        output_dir=work_output / _module_slug(module),
                        engine=str(getattr(base_cfg.portfolio, "engine", "") or ""),
                        transaction_cost_enabled=bool(getattr(base_cfg.transaction_cost, "enable", False)),
                        error="; ".join(base_errors),
                    )
                    for module in targets
                ]
                summary_writer.write_many(results)
                _cleanup_output_root(output_dir, keep_names=_batch_keep_names(keep_artifacts=keep_artifacts))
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
                        base_output=work_output,
                        cleanup_output=not keep_artifacts,
                        runtime_options=runtime_options,
                    )
                    results.append(res)
                    summary_writer.write(res)
                    progress.set_postfix_str(f"{_module_slug(module)}:{res.status}")
        _cleanup_output_root(output_dir, keep_names=_batch_keep_names(keep_artifacts=keep_artifacts))
        print(summary_path)
        return 0 if all(r.status in {"completed", "no_signal"} for r in results) else 1
    finally:
        if price_cache is not None:
            price_cache.cleanup()
        if not keep_artifacts:
            _remove_path(work_output)


if __name__ == "__main__":
    raise SystemExit(main())
