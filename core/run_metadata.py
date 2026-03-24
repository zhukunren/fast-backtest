from __future__ import annotations

import hashlib
from importlib.metadata import PackageNotFoundError, version as dist_version
import json
import os
import platform
import subprocess
import sys
from dataclasses import asdict, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


_SENSITIVE_ENV_KEYS = {
    "MYSQL_PASSWORD",
    "QWEN_API_KEY",
    "TUSHARE_TOKEN",
    "TS_TOKEN",
    "AI_API_KEY",
    "OPENAI_API_KEY",
}


def create_run_id() -> str:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    return f"{ts}_{os.getpid()}"


def _safe_env_snapshot(keys: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in keys:
        if key not in os.environ:
            continue
        if key in _SENSITIVE_ENV_KEYS:
            out[key] = "<set>"
        else:
            out[key] = os.environ.get(key, "")
    return out


def _truthy(val: str | None, *, default: bool = True) -> bool:
    if val is None:
        return default
    return str(val).strip().lower() not in {"0", "false", "no", "off", ""}


def _run_git(repo_root: Path, args: list[str]) -> str | None:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
    except Exception:
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def _git_snapshot(repo_root: Path) -> dict[str, Any] | None:
    if not repo_root or not Path(repo_root).exists():
        return None
    head = _run_git(repo_root, ["rev-parse", "HEAD"])
    if not head:
        return None
    branch = _run_git(repo_root, ["rev-parse", "--abbrev-ref", "HEAD"])
    describe = _run_git(repo_root, ["describe", "--tags", "--always", "--dirty"])
    status = _run_git(repo_root, ["status", "--porcelain"])
    dirty = bool(status)
    staged = 0
    unstaged = 0
    untracked = 0
    if status:
        for line in status.splitlines():
            if line.startswith("??"):
                untracked += 1
            else:
                if len(line) >= 1 and line[0] != " ":
                    staged += 1
                if len(line) >= 2 and line[1] != " ":
                    unstaged += 1
    return {
        "commit": head,
        "branch": branch or None,
        "describe": describe or None,
        "dirty": dirty,
        "status": {
            "staged": staged,
            "unstaged": unstaged,
            "untracked": untracked,
        },
    }


def _hash_file(path: Path, *, max_bytes: int) -> str | None:
    try:
        size = path.stat().st_size
    except Exception:
        return None
    if size > max_bytes:
        return None
    sha = hashlib.sha256()
    try:
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                sha.update(chunk)
        return sha.hexdigest()
    except Exception:
        return None


def _count_rows(path: Path, *, max_bytes: int) -> int | None:
    try:
        size = path.stat().st_size
    except Exception:
        return None
    if size > max_bytes:
        return None
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as f:
            # 统计行数，减去表头
            count = sum(1 for _ in f)
        if count <= 0:
            return 0
        return max(count - 1, 0)
    except Exception:
        return None


def _file_stats(path: Path, *, hash_max_bytes: int, rows_max_bytes: int) -> dict[str, Any]:
    stats: dict[str, Any] = {"path": str(path)}
    try:
        st = path.stat()
    except Exception:
        stats["exists"] = False
        return stats
    stats["exists"] = True
    stats["size_bytes"] = st.st_size
    stats["mtime"] = datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")
    stats["sha256"] = _hash_file(path, max_bytes=hash_max_bytes)
    stats["rows"] = _count_rows(path, max_bytes=rows_max_bytes)
    return stats


def _dir_stats(path: Path, *, max_files: int = 200000) -> dict[str, Any]:
    stats: dict[str, Any] = {"path": str(path)}
    if not path.exists() or not path.is_dir():
        stats["exists"] = False
        return stats
    stats["exists"] = True
    try:
        names = sorted(os.listdir(path), key=str.casefold)
    except Exception as e:
        stats["error"] = str(e)
        return stats
    if len(names) > max_files:
        stats["file_count"] = len(names)
        stats["skipped"] = f"too_many_files>{max_files}"
        return stats
    total_bytes = 0
    latest_mtime = None
    earliest_mtime = None
    file_count = 0
    for name in names:
        p = path / name
        if not p.is_file():
            continue
        file_count += 1
        try:
            st = p.stat()
        except Exception:
            continue
        total_bytes += st.st_size
        mtime = st.st_mtime
        latest_mtime = mtime if latest_mtime is None else max(latest_mtime, mtime)
        earliest_mtime = mtime if earliest_mtime is None else min(earliest_mtime, mtime)
    stats["file_count"] = file_count
    stats["total_bytes"] = total_bytes
    if latest_mtime is not None:
        stats["latest_mtime"] = datetime.fromtimestamp(latest_mtime).isoformat(timespec="seconds")
    if earliest_mtime is not None:
        stats["earliest_mtime"] = datetime.fromtimestamp(earliest_mtime).isoformat(timespec="seconds")
    return stats


def _build_data_manifest() -> dict[str, Any] | None:
    local_dir_env = os.environ.get("LOCAL_DATA_DIR") or os.environ.get("SAMPLE_DATA_DIR")
    if not local_dir_env:
        return None
    local_dir = Path(local_dir_env).expanduser().resolve()
    manifest: dict[str, Any] = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source": "local",
        "local_dir": str(local_dir),
    }
    hash_max_mb = int(os.environ.get("DATA_MANIFEST_HASH_MAX_MB", "50") or "50")
    rows_max_mb = int(os.environ.get("DATA_MANIFEST_ROWS_MAX_MB", "50") or "50")
    hash_max_bytes = max(hash_max_mb, 1) * 1024 * 1024
    rows_max_bytes = max(rows_max_mb, 1) * 1024 * 1024
    max_files = int(os.environ.get("DATA_MANIFEST_MAX_FILES", "200000") or "200000")

    manifest["trade_calendar"] = _file_stats(
        local_dir / "trade_calendar.csv",
        hash_max_bytes=hash_max_bytes,
        rows_max_bytes=rows_max_bytes,
    )
    manifest["stock_basic"] = _file_stats(
        local_dir / "stock_basic.csv",
        hash_max_bytes=hash_max_bytes,
        rows_max_bytes=rows_max_bytes,
    )
    manifest["prices_dir"] = _dir_stats(local_dir / "prices", max_files=max_files)

    write_manifest = _truthy(os.environ.get("DATA_MANIFEST_WRITE"), default=True)
    if write_manifest:
        manifest_path = local_dir / "manifest.json"
        try:
            payload = json.dumps(manifest, ensure_ascii=True, indent=2)
            manifest_path.write_text(payload, encoding="utf-8")
            manifest["manifest_path"] = str(manifest_path)
        except Exception as e:
            manifest["manifest_error"] = str(e)
    return manifest


def _config_snapshot(cfg) -> dict[str, Any]:
    paths = {
        "repo_root": str(cfg.paths.repo_root),
        "data_root": str(cfg.paths.data_root),
        "signal_data": str(cfg.paths.signal_data),
        "stock_data": str(cfg.paths.stock_data),
        "trade_data": str(cfg.paths.trade_data),
        "return_date": str(cfg.paths.return_date),
        "return_date_with_returns": str(cfg.paths.return_date_with_returns),
        "net_value_unique_date": str(cfg.paths.net_value_unique_date),
    }
    backtest = {
        "default_stock_code": cfg.backtest.default_stock_code,
        "start_time": cfg.backtest.start_time,
        "end_time": cfg.backtest.end_time,
        "offset_days": cfg.backtest.offset_days,
        "universe_prefixes": list(cfg.backtest.universe_prefixes),
        "exclude_bj": cfg.backtest.exclude_bj,
        "exclude_st": cfg.backtest.exclude_st,
    }
    run = {
        "clear_outputs": cfg.run.clear_outputs,
        "clear_all_tables": cfg.run.clear_all_tables,
        "plot_net_value": cfg.run.plot_net_value,
        "compute_metrics": cfg.run.compute_metrics,
        "fast_pipeline": cfg.run.fast_pipeline,
        "build_topn_trade_segments_report": cfg.run.build_topn_trade_segments_report,
        "profile_timing": cfg.run.profile_timing,
        "quiet": cfg.run.quiet,
        "apply_timing_in_trade_function": cfg.run.apply_timing_in_trade_function,
        "precheck_tradable_topn": cfg.run.precheck_tradable_topn,
        "topn_candidate_factor": cfg.run.topn_candidate_factor,
        "exec_buy_timing": cfg.run.exec_buy_timing,
        "exec_sell_timing": cfg.run.exec_sell_timing,
        "exec_shift_t1": cfg.run.exec_shift_t1,
        "exec_allow_intraday": cfg.run.exec_allow_intraday,
        "check_trade_calendar": cfg.run.check_trade_calendar,
        "trade_calendar_missing_warn_ratio": cfg.run.trade_calendar_missing_warn_ratio,
        "pydantic_validate": cfg.run.pydantic_validate,
        "pydantic_validate_sample": cfg.run.pydantic_validate_sample,
    }
    joblib_cfg = {
        "n_jobs": cfg.joblib.n_jobs,
        "batch_size": cfg.joblib.batch_size,
    }
    performance = {
        "debug_stock_list": cfg.performance.debug_stock_list,
        "state_machine_jit": cfg.performance.state_machine_jit,
        "net_value_jit": cfg.performance.net_value_jit,
    }
    strategy = {"module": cfg.strategy.module}
    mysql = {
        "host": cfg.mysql.host,
        "port": cfg.mysql.port,
        "charset": cfg.mysql.charset,
        "stock_db": cfg.mysql.stock_db,
        "index_db": cfg.mysql.index_db,
        "driver": cfg.mysql.driver,
    }
    ai = {
        "provider": cfg.ai.provider,
        "model": cfg.ai.model,
        "base_url": cfg.ai.base_url,
        "temperature": cfg.ai.temperature,
        "max_tokens": cfg.ai.max_tokens,
        "timeout_sec": cfg.ai.timeout_sec,
        "max_iters": cfg.ai.max_iters,
        "candidates_per_iter": cfg.ai.candidates_per_iter,
        "candidate_gen_workers": cfg.ai.candidate_gen_workers,
        "output_dir": cfg.ai.output_dir,
        "promote_on_success": cfg.ai.promote_on_success,
        "static_validate": getattr(cfg.ai, "static_validate", None),
        "min_trades": getattr(cfg.ai, "min_trades", None),
        "min_num_days": getattr(cfg.ai, "min_num_days", None),
    }
    diagnostics_cfg = getattr(cfg, "diagnostics", None)
    diagnostics = {
        "enabled": getattr(diagnostics_cfg, "enabled", None),
        "multi_start_enabled": getattr(diagnostics_cfg, "multi_start_enabled", None),
        "multi_start_step_days": getattr(diagnostics_cfg, "multi_start_step_days", None),
        "multi_start_window_days": getattr(diagnostics_cfg, "multi_start_window_days", None),
        "multi_start_max_starts": getattr(diagnostics_cfg, "multi_start_max_starts", None),
        "robust_lambda": getattr(diagnostics_cfg, "robust_lambda", None),
        "robust_gamma": getattr(diagnostics_cfg, "robust_gamma", None),
        "max_top1_profit_share": getattr(diagnostics_cfg, "max_top1_profit_share", None),
        "max_trade_return_hhi": getattr(diagnostics_cfg, "max_trade_return_hhi", None),
        "min_multi_start_robust_score": getattr(diagnostics_cfg, "min_multi_start_robust_score", None),
    }
    transaction_cost = {
        "enable": cfg.transaction_cost.enable,
        "commission_rate": cfg.transaction_cost.commission_rate,
        "min_commission": cfg.transaction_cost.min_commission,
        "stamp_duty_rate": cfg.transaction_cost.stamp_duty_rate,
        "slippage_bps": cfg.transaction_cost.slippage_bps,
        "include_buy_commission": cfg.transaction_cost.include_buy_commission,
        "include_sell_commission": cfg.transaction_cost.include_sell_commission,
    }
    portfolio = {
        "engine": cfg.portfolio.engine,
        "empty_reentry_mode": getattr(cfg.portfolio, "empty_reentry_mode", "fill_all"),
        "slot_assignment_mode": getattr(cfg.portfolio, "slot_assignment_mode", "fixed"),
        "enable_group_diversify": getattr(cfg.portfolio, "enable_group_diversify", False),
        "diversify_group_by": getattr(cfg.portfolio, "diversify_group_by", "none"),
        "max_per_group_per_day": getattr(cfg.portfolio, "max_per_group_per_day", 0),
        "group_cap_fallback": getattr(cfg.portfolio, "group_cap_fallback", "relax"),
        "initial_capital": cfg.portfolio.initial_capital,
        "position_size_method": cfg.portfolio.position_size_method,
        "max_positions": cfg.portfolio.max_positions,
        "max_single_position_pct": cfg.portfolio.max_single_position_pct,
        "max_gross_exposure": cfg.portfolio.max_gross_exposure,
        "cash_buffer_pct": cfg.portfolio.cash_buffer_pct,
        "allow_partial_fill": cfg.portfolio.allow_partial_fill,
        "lot_size": cfg.portfolio.lot_size,
    }
    trade_constraints = {
        "enable_no_trade_day": cfg.trade_constraints.enable_no_trade_day,
        "enable_limit": cfg.trade_constraints.enable_limit,
        "limit_up_pct": cfg.trade_constraints.limit_up_pct,
        "limit_down_pct": cfg.trade_constraints.limit_down_pct,
        "enable_volume_limit": cfg.trade_constraints.enable_volume_limit,
        "max_participation_rate": cfg.trade_constraints.max_participation_rate,
        "require_next_bar": cfg.trade_constraints.require_next_bar,
    }
    return {
        "paths": paths,
        "backtest": backtest,
        "run": run,
        "joblib": joblib_cfg,
        "performance": performance,
        "strategy": strategy,
        "mysql": mysql,
        "ai": ai,
        "diagnostics": diagnostics,
        "transaction_cost": transaction_cost,
        "portfolio": portfolio,
        "trade_constraints": trade_constraints,
    }


def _distribution_version(dist_name: str) -> str | None:
    name = str(dist_name or "").strip()
    if name == "":
        return None
    try:
        value = dist_version(name)
    except PackageNotFoundError:
        return None
    except Exception:
        return None
    value = str(value).strip()
    return value or None


def _version_snapshot() -> dict[str, Any]:
    versions = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
    }
    for dist_name in ("numpy", "pandas", "joblib"):
        resolved = _distribution_version(dist_name)
        if resolved:
            versions[dist_name] = resolved
    return versions


def build_run_metadata(
    cfg,
    *,
    run_id: str,
    start_time: str | None = None,
    end_time: str | None = None,
    fast_pipeline: bool | None = None,
    strategy_module: str | None = None,
    strategy_meta: Any | None = None,
    execution_policy: Any | None = None,
    risk_cfg: Any | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    env_keys = [
        "STRATEGY_MODULE",
        "FAST_PIPELINE",
        "CLEAR_OUTPUTS",
        "CLEAR_ALL_TABLES",
        "COMPUTE_METRICS",
        "PROFILE_TIMING",
        "RUN_QUIET",
        "RUN_META_GIT",
        "STATE_MACHINE_JIT",
        "OFFSET_DAYS",
        "LOOKBACK_DAYS",
        "EXEC_BUY_TIMING",
        "EXEC_SELL_TIMING",
        "EXEC_SHIFT_T1",
        "EXEC_ALLOW_INTRADAY",
        "APPLY_TIMING_IN_TRADE_FUNCTION",
        "PRECHECK_TRADABLE_TOPN",
        "BUILD_TOPN_TRADE_SEGMENTS_REPORT",
        "TOPN_CANDIDATE_FACTOR",
        "CHECK_TRADE_CALENDAR",
        "TRADE_CALENDAR_MISSING_WARN_RATIO",
        "PYDANTIC_VALIDATE",
        "PYDANTIC_VALIDATE_SAMPLE",
        "AI_OUTPUT_DIR",
        "AI_MODEL",
        "AI_TEMPERATURE",
        "AI_MAX_TOKENS",
        "AI_MAX_ITERS",
        "AI_TIMEOUT_SEC",
        "AI_CANDIDATES_PER_ITER",
        "AI_CANDIDATE_GEN_WORKERS",
        "AI_STATIC_VALIDATE",
        "AI_MIN_TRADES",
        "AI_MIN_NUM_DAYS",
        "DIAGNOSTICS_ENABLED",
        "DIAGNOSTICS_MULTI_START_ENABLED",
        "DIAGNOSTICS_MULTI_START_STEP_DAYS",
        "DIAGNOSTICS_MULTI_START_WINDOW_DAYS",
        "DIAGNOSTICS_MULTI_START_MAX_STARTS",
        "DIAGNOSTICS_ROBUST_LAMBDA",
        "DIAGNOSTICS_ROBUST_GAMMA",
        "DIAGNOSTICS_MAX_TOP1_PROFIT_SHARE",
        "DIAGNOSTICS_MAX_TRADE_RETURN_HHI",
        "DIAGNOSTICS_MIN_MULTI_START_ROBUST_SCORE",
        "LOCAL_DATA_DIR",
        "SAMPLE_DATA_DIR",
        "DATA_MANIFEST_WRITE",
        "DATA_MANIFEST_HASH_MAX_MB",
        "DATA_MANIFEST_ROWS_MAX_MB",
        "DATA_MANIFEST_MAX_FILES",
        "EXPERIMENT_NAME",
        "EXPERIMENT_TAG",
        "SUBMISSION_SUITE_CASE",
        "TUSHARE_TOKEN",
        "TS_TOKEN",
        "QWEN_API_KEY",
        "TC_ENABLE",
        "TC_COMMISSION_RATE",
        "TC_MIN_COMMISSION",
        "TC_STAMP_DUTY_RATE",
        "TC_SLIPPAGE_BPS",
        "PORTFOLIO_ENGINE",
        "PORTFOLIO_EMPTY_REENTRY_MODE",
        "PORTFOLIO_SLOT_ASSIGNMENT_MODE",
        "PORTFOLIO_ENABLE_GROUP_DIVERSIFY",
        "PORTFOLIO_DIVERSIFY_GROUP_BY",
        "PORTFOLIO_MAX_PER_GROUP_PER_DAY",
        "PORTFOLIO_GROUP_CAP_FALLBACK",
        "PORTFOLIO_INITIAL_CAPITAL",
        "PORTFOLIO_POSITION_SIZE_METHOD",
        "PORTFOLIO_MAX_POSITIONS",
        "PORTFOLIO_MAX_SINGLE_POSITION_PCT",
        "PORTFOLIO_MAX_GROSS_EXPOSURE",
        "PORTFOLIO_CASH_BUFFER_PCT",
        "PORTFOLIO_ALLOW_PARTIAL_FILL",
        "PORTFOLIO_LOT_SIZE",
        "TC_NO_TRADE_DAY",
        "TC_LIMIT_ENABLE",
        "TC_LIMIT_UP_PCT",
        "TC_LIMIT_DOWN_PCT",
        "TC_VOLUME_LIMIT",
        "TC_MAX_PARTICIPATION",
        "TC_REQUIRE_NEXT_BAR",
    ]

    meta = {
        "run_id": run_id,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "strategy_module": strategy_module,
        "strategy_meta": asdict(strategy_meta) if is_dataclass(strategy_meta) else strategy_meta,
        "backtest": {
            "start_time": start_time,
            "end_time": end_time,
            "fast_pipeline": fast_pipeline,
            "offset_days": cfg.backtest.offset_days,
        },
        "config": _config_snapshot(cfg),
        "env_overrides": _safe_env_snapshot(env_keys),
        "versions": _version_snapshot(),
    }
    include_git = _truthy(os.environ.get("RUN_META_GIT"), default=True)
    meta["git"] = _git_snapshot(Path(cfg.paths.repo_root)) if include_git else None
    data_manifest = _build_data_manifest()
    if data_manifest is not None:
        meta["data_manifest"] = data_manifest
    if execution_policy is None:
        meta["execution_policy"] = None
    elif hasattr(execution_policy, "to_dict"):
        meta["execution_policy"] = execution_policy.to_dict()
    elif isinstance(execution_policy, dict):
        meta["execution_policy"] = execution_policy
    else:
        meta["execution_policy"] = None
    if risk_cfg is None:
        meta["risk_control"] = None
    elif hasattr(risk_cfg, "to_dict"):
        meta["risk_control"] = risk_cfg.to_dict()
    elif isinstance(risk_cfg, dict):
        meta["risk_control"] = risk_cfg
    else:
        meta["risk_control"] = None
    if extra:
        meta["extra"] = extra
    return meta


def write_run_metadata(output_dir: Path, metadata: dict[str, Any], *, filename: str = "run_meta.json") -> Path:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / filename
    payload = json.dumps(metadata, ensure_ascii=True, indent=2)
    path.write_text(payload, encoding="utf-8")
    return path
