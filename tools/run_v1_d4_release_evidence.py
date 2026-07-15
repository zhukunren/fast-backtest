"""Collect fail-closed D4 evidence for the V1 breaking release cutover."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time
from typing import Any, Mapping, Sequence
from uuid import uuid4

import psutil


ROOT = Path(__file__).resolve().parents[1]
ENGINE_IDS = ("legacy", "slot", "slot_broker", "broker", "fixed_rebalance")
FLOAT_DECIMALS = 10
RSS_POLL_INTERVAL_SEC = 0.01
OUTPUT_ENV_NAMES = {
    "SIGNAL_DATA_DIR": "signal_data",
    "STOCK_DATA_DIR": "stock_data",
    "TRADE_DATA_DIR": "trade_data",
    "RETURN_DATE_DIR": "return_date",
    "RETURN_DATE_WITH_RETURNS_DIR": "return_date_with_returns",
    "NET_VALUE_UNIQUE_DATE_DIR": "net_value_unique_date",
}


def _json_bytes(payload: object) -> bytes:
    return (json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_json_bytes(payload))


def _write_json_atomic(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_bytes(_json_bytes(payload))
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_tree(root: Path) -> str:
    digest = hashlib.sha256()
    if not root.is_dir():
        return digest.hexdigest()
    files = sorted((path for path in root.rglob("*") if path.is_file()), key=lambda path: str(path).casefold())
    for path in files:
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(bytes.fromhex(_sha256_file(path)))
    return digest.hexdigest()


def _git_value(repo_root: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=str(repo_root),
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return completed.stdout.strip() if completed.returncode == 0 else ""


def _release_identity(repo_root: Path) -> dict[str, object]:
    status = _git_value(repo_root, "status", "--short")
    return {
        "repo_root": str(repo_root.resolve()),
        "head": _git_value(repo_root, "rev-parse", "HEAD"),
        "branch": _git_value(repo_root, "branch", "--show-current"),
        "dirty": bool(status),
        "status_sha256": _sha256_bytes((status + "\n").encode("utf-8")),
    }


def _normalize_scalar(value: object) -> object:
    import pandas as pd

    if value is None:
        return None
    if isinstance(value, Mapping):
        return {
            str(key): _normalize_scalar(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]).casefold())
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_normalize_scalar(item) for item in value]
    if isinstance(value, (pd.Timestamp,)):
        return None if pd.isna(value) else value.isoformat()
    if hasattr(value, "item") and not isinstance(value, (str, bytes, bytearray)):
        try:
            return _normalize_scalar(value.item())
        except (TypeError, ValueError):
            pass
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if math.isnan(value):
            return None
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        rounded = round(value, FLOAT_DECIMALS)
        return 0.0 if rounded == 0 else rounded
    try:
        if bool(pd.isna(value)):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except (TypeError, ValueError):
            pass
    if isinstance(value, bytes):
        return value.hex()
    return value if isinstance(value, str) else str(value)


def _frame_evidence(frame: object) -> dict[str, object] | None:
    import pandas as pd

    if not isinstance(frame, pd.DataFrame):
        return None
    if frame.empty and len(frame.columns) == 0:
        return None
    columns = [str(column) for column in frame.columns]
    dtypes = [str(dtype) for dtype in frame.dtypes]
    digest = hashlib.sha256()
    digest.update(_json_bytes({"columns": columns, "dtypes": dtypes, "float_decimals": FLOAT_DECIMALS}))
    for row in frame.itertuples(index=False, name=None):
        digest.update(json.dumps([_normalize_scalar(value) for value in row], ensure_ascii=True, separators=(",", ":")).encode("utf-8"))
        digest.update(b"\n")
    trade_dates = None
    trade_date_sorted = None
    if "trade_date" in frame.columns:
        parsed = pd.to_datetime(frame["trade_date"], errors="coerce")
        valid = parsed.dropna()
        trade_dates = {
            "first": valid.iloc[0].isoformat() if not valid.empty else None,
            "last": valid.iloc[-1].isoformat() if not valid.empty else None,
        }
        trade_date_sorted = bool(valid.is_monotonic_increasing)
    return {
        "rows": int(len(frame)),
        "columns": columns,
        "dtypes": dtypes,
        "trade_dates": trade_dates,
        "trade_date_sorted": trade_date_sorted,
        "canonical_sha256": digest.hexdigest(),
    }


def _add_frame(target: dict[str, dict[str, object]], name: str, frame: object) -> None:
    evidence = _frame_evidence(frame)
    if evidence is not None:
        target[name] = evidence


def _add_frame_mapping(target: dict[str, dict[str, object]], prefix: str, frames: object) -> None:
    if not isinstance(frames, Mapping):
        return
    for name, frame in sorted(frames.items(), key=lambda item: str(item[0]).casefold()):
        _add_frame(target, f"{prefix}/{name}", frame)


def _canonical_result(result: object, *, engine_id: str) -> dict[str, object]:
    frames: dict[str, dict[str, object]] = {}
    scalars: dict[str, object] = {"engine_id": engine_id}
    if hasattr(result, "request") and hasattr(result, "payload"):
        request = result.request
        payload = result.payload
        scalars.update(
            {
                "mode": str(getattr(request, "mode", "")),
                "signal_stock_count": int(getattr(request, "signal_stock_count", 0) or 0),
                "schema_version": int(getattr(result, "schema_version", 0) or 0),
            }
        )
        metrics = getattr(payload, "metrics", None)
        for name in ("final_net_value", "max_drawdown", "actual_segment_trade_count", "actual_segment_avg_trade_return", "actual_segment_win_rate"):
            scalars[name] = _normalize_scalar(getattr(metrics, name, None))
        _add_frame(frames, "equity_curve", getattr(payload, "equity_curve", None))
        decision = getattr(payload, "decision_artifacts", None)
        for label, name in (
            ("decision.backtest_summary", "backtest_summary_df"),
            ("decision.input_report", "input_report_df"),
            ("decision.selected", "selected_df"),
            ("decision.candidate", "candidate_df"),
            ("decision.daily_summary", "daily_summary_df"),
        ):
            _add_frame(frames, label, getattr(decision, name, None))
        topn_segments = getattr(decision, "topn_segments", None)
        for label, name in (
            ("decision.topn_all_dates", "all_trade_dates_df"),
            ("decision.topn_report", "report_df"),
            ("decision.topn_trade_segments", "topn_trade_segments_df"),
            ("decision.topn_trade_segments_summary", "topn_trade_segments_summary_df"),
        ):
            _add_frame(frames, label, getattr(topn_segments, name, None))
        execution = getattr(payload, "execution", None)
        for label, name in (
            ("execution.trade_segments", "trade_segments_df"),
            ("execution.trade_segments_summary", "trade_segments_summary_df"),
            ("execution.risk_control_summary", "risk_control_summary_df"),
            ("execution.risk_control_events", "risk_control_events_df"),
            ("execution.cost_summary", "cost_summary_df"),
            ("execution.orders", "orders_df"),
            ("execution.fills", "fills_df"),
            ("execution.risk_orders", "risk_orders_df"),
            ("execution.risk_fills", "risk_fills_df"),
            ("execution.rejections", "rejections_df"),
            ("execution.daily_state", "daily_state_df"),
            ("execution.positions", "positions_df"),
        ):
            _add_frame(frames, label, getattr(execution, name, None))
        _add_frame_mapping(frames, "execution.trading_frames", getattr(execution, "trading_frames", None))
        _add_frame_mapping(frames, "execution.processed_frames", getattr(execution, "processed_frames", None))
    else:
        scalars.update(
            {
                "mode": str(getattr(result, "mode", "")),
                "signal_stock_count": int(getattr(result, "signal_stock_count", 0) or 0),
                "schema_version": 1,
            }
        )
        for name in ("final_net_value", "max_drawdown", "actual_segment_trade_count", "actual_segment_avg_trade_return", "actual_segment_win_rate"):
            scalars[name] = _normalize_scalar(getattr(result, name, None))
        accessors = (
            ("equity_curve", "net_value_df_or_none"),
            ("decision.backtest_summary", "backtest_summary_df_or_none"),
            ("decision.input_report", "signal_input_report_df_or_none"),
            ("decision.selected", "topn_df_or_none"),
            ("decision.candidate", "candidate_df_or_none"),
            ("decision.daily_summary", "signal_daily_summary_df_or_none"),
            ("decision.topn_trade_segments", "topn_trade_segments_df_or_none"),
            ("decision.topn_trade_segments_summary", "topn_trade_segments_summary_df_or_none"),
            ("execution.trade_segments", "trade_segments_df_or_none"),
            ("execution.trade_segments_summary", "trade_segments_summary_df_or_none"),
            ("execution.risk_control_summary", "risk_control_summary_df_or_none"),
            ("execution.risk_control_events", "risk_control_events_df_or_none"),
            ("execution.cost_summary", "cost_summary_df_or_none"),
            ("execution.orders", "portfolio_orders_df_or_none"),
            ("execution.fills", "portfolio_fills_df_or_none"),
            ("execution.rejections", "portfolio_rejections_df_or_none"),
            ("execution.daily_state", "portfolio_daily_state_df_or_none"),
        )
        for label, accessor_name in accessors:
            accessor = getattr(result, accessor_name, None)
            _add_frame(frames, label, accessor() if callable(accessor) else None)
        items = getattr(result, "sorted_return_date_with_returns_items", None)
        if callable(items):
            _add_frame_mapping(frames, "execution.processed_frames", dict(items()))
        artifacts = getattr(result, "artifacts_or_none", lambda: None)()
        topn_segments = getattr(artifacts, "topn_segments_or_empty", lambda: None)()
        _add_frame(frames, "decision.topn_all_dates", getattr(topn_segments, "all_trade_dates_df", None))
        _add_frame(frames, "decision.topn_report", getattr(topn_segments, "report_df", None))
        stage = getattr(artifacts, "stage_or_empty", lambda: None)()
        _add_frame_mapping(frames, "execution.trading_frames", getattr(stage, "trading_dfs", None))
        diagnostics = getattr(stage, "diagnostics", None)
        final_positions = diagnostics.get("final_positions") if isinstance(diagnostics, Mapping) else None
        if isinstance(final_positions, list):
            import pandas as pd

            _add_frame(frames, "execution.positions", pd.DataFrame(final_positions))
    canonical_payload = {"scalars": scalars, "frames": frames}
    return {
        **canonical_payload,
        "canonical_sha256": _sha256_bytes(_json_bytes(canonical_payload)),
        "float_decimals": FLOAT_DECIMALS,
    }


def _configure_worker_environment(args: argparse.Namespace) -> None:
    os.environ["PORTFOLIO_ENGINE"] = args.engine
    os.environ["RUN_QUIET"] = "1"
    os.environ["PROFILE_TIMING"] = "1"
    os.environ["NUMBA_CACHE_DIR"] = str(Path(args.numba_cache_dir).resolve())
    if args.local_data_dir:
        os.environ["LOCAL_DATA_DIR"] = str(Path(args.local_data_dir).resolve())
    else:
        os.environ.pop("LOCAL_DATA_DIR", None)
    if args.output_root:
        output_root = Path(args.output_root).resolve()
        for env_name, relative in OUTPUT_ENV_NAMES.items():
            os.environ[env_name] = str(output_root / relative)
    if args.engine == "fixed_rebalance":
        os.environ["MYSQL_DAILY_FIELDS"] = "amount"
        codes = tuple(code for code in args.stock_codes.split(",") if code)
        if len(codes) < 2:
            raise ValueError("fixed_rebalance evidence requires at least two stock codes")
        os.environ["FIXED_REBALANCE_TARGET_WEIGHTS"] = json.dumps({codes[0]: 0.5, codes[1]: 0.5})
        os.environ["FIXED_REBALANCE_SYMBOL_TYPE"] = "stock"


def _load_target_profile(repo_root: Path):
    sys.path.insert(0, str(repo_root))
    profile_path = repo_root / "tools" / "profile_backtest.py"
    spec = importlib.util.spec_from_file_location("_v1_d4_target_profile", profile_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load target profile module: {profile_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _worker_overrides(
    profile_module,
    args: argparse.Namespace,
    *,
    fast_pipeline: bool,
) -> tuple[dict[str, object], dict[str, object]]:
    options = {
        "start_date": args.start_date,
        "end_date": args.end_date,
        "stock_limit": 0,
        "stock_codes": args.stock_codes,
        "n_jobs": args.n_jobs,
        "offset_days": args.offset_days,
        "panel_source": "parquet",
        "panel_path": args.panel_path,
        "panel_batch_codes": 0,
        "panel_read_workers": 1,
        "panel_inject_market_rank": True,
        "strategy_module": args.strategy_module,
        "build_topn_trade_segments": args.build_topn,
        "jit": args.jit,
    }
    overrides = profile_module._build_mysql_profile_overrides(options)
    overrides["run.fast_pipeline"] = bool(fast_pipeline)
    overrides["run.profile_timing"] = True
    overrides["run.quiet"] = True
    overrides["run.plot_net_value"] = False
    return options, overrides


def _profile_worker(args: argparse.Namespace) -> dict[str, object]:
    repo_root = Path(args.repo_root).resolve()
    os.chdir(repo_root)
    _configure_worker_environment(args)
    profile_module = _load_target_profile(repo_root)
    options, _ = _worker_overrides(profile_module, args, fast_pipeline=not args.write_outputs)
    original_builder = profile_module._build_mysql_profile_overrides

    def build_overrides(raw_options: dict[str, object]) -> dict[str, object]:
        overrides = original_builder(raw_options)
        overrides["run.fast_pipeline"] = not args.write_outputs
        return overrides

    captured: dict[str, object] = {}
    original_payload = profile_module._profile_payload_from_result

    def build_payload(*, case: str, elapsed: float, result: object, extra=None):
        payload = original_payload(case=case, elapsed=elapsed, result=result, extra=extra)
        if args.canonical:
            captured["canonical_result"] = _canonical_result(result, engine_id=args.engine)
        return payload

    profile_module._build_mysql_profile_overrides = build_overrides
    profile_module._profile_payload_from_result = build_payload
    payload = profile_module._run_case("mysql_real", options=options)
    result: dict[str, object] = {
        "ok": True,
        "kind": "profile",
        "engine": args.engine,
        "release": _release_identity(repo_root),
        "profile": payload,
        **captured,
    }
    if args.write_outputs and (repo_root / "backtest" / "artifacts").is_dir():
        from backtest.artifacts import list_ready_generations, resolve_current_generation
        from tools.inspect_run_artifacts import inspect_artifact_generation

        output_root = Path(args.output_root).resolve()
        snapshot = resolve_current_generation(output_root)
        result["generation"] = {
            "current_generation_id": snapshot.generation_id,
            "ready_generations": list(list_ready_generations(output_root)),
            "manifest": snapshot.manifest,
            "inspection": inspect_artifact_generation(output_root),
        }
    return result


def _session_worker(args: argparse.Namespace) -> dict[str, object]:
    repo_root = Path(args.repo_root).resolve()
    os.chdir(repo_root)
    _configure_worker_environment(args)
    profile_module = _load_target_profile(repo_root)
    _, overrides = _worker_overrides(profile_module, args, fast_pipeline=False)
    from app.backtest_session_service import run_backtest_session
    from backtest.artifacts import list_ready_generations, resolve_current_generation
    from config import apply_config_overrides, get_config
    from tools.inspect_run_artifacts import inspect_artifact_generation

    cfg = apply_config_overrides(get_config(reload=True), overrides)
    outcome = run_backtest_session(
        cfg,
        raw_print=lambda *unused_args, **unused_kwargs: None,
        print_summary=False,
        stock_code_list=tuple(code for code in args.stock_codes.split(",") if code),
    )
    if outcome.result is None:
        raise RuntimeError("application session completed without a RunResult")
    output_root = Path(args.output_root).resolve()
    snapshot = resolve_current_generation(output_root)
    return {
        "ok": True,
        "kind": "session",
        "engine": args.engine,
        "release": _release_identity(repo_root),
        "run_id": outcome.ctx.run_id,
        "canonical_result": _canonical_result(outcome.result, engine_id=args.engine) if args.canonical else None,
        "generation": {
            "current_generation_id": snapshot.generation_id,
            "ready_generations": list(list_ready_generations(output_root)),
            "manifest": snapshot.manifest,
            "inspection": inspect_artifact_generation(output_root),
        },
    }


def _worker_main(args: argparse.Namespace) -> int:
    try:
        payload = _session_worker(args) if args.kind == "session" else _profile_worker(args)
    except Exception as exc:
        payload = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    _write_json(Path(args.json_out), payload)
    return 0 if payload.get("ok") else 1


def _process_tree_rss(root_process: psutil.Process, known: dict[int, psutil.Process]) -> int:
    try:
        for process in root_process.children(recursive=True):
            known[process.pid] = process
    except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
        pass
    total = 0
    for pid, process in list(known.items()):
        try:
            total += int(process.memory_info().rss)
        except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
            known.pop(pid, None)
    return total


def _run_worker(
    *,
    repo_root: Path,
    engine: str,
    panel_path: Path,
    stock_codes: Sequence[str],
    start_date: str,
    end_date: str,
    strategy_module: str,
    n_jobs: int,
    output_path: Path,
    log_path: Path,
    numba_cache_dir: Path,
    canonical: bool,
    write_outputs: bool = False,
    output_root: Path | None = None,
    kind: str = "profile",
    jit: str = "on",
    build_topn: bool = False,
    local_data_dir: Path | None = None,
) -> dict[str, object]:
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "_worker",
        "--kind", kind,
        "--repo-root", str(repo_root.resolve()),
        "--engine", engine,
        "--panel-path", str(panel_path.resolve()),
        "--stock-codes", ",".join(stock_codes),
        "--start-date", start_date,
        "--end-date", end_date,
        "--strategy-module", strategy_module,
        "--n-jobs", str(n_jobs),
        "--jit", jit,
        "--numba-cache-dir", str(numba_cache_dir.resolve()),
        "--json-out", str(output_path.resolve()),
    ]
    if canonical:
        command.append("--canonical")
    if write_outputs:
        command.append("--write-outputs")
    if output_root is not None:
        command.extend(["--output-root", str(output_root.resolve())])
    if build_topn:
        command.append("--build-topn")
    if local_data_dir is not None:
        command.extend(["--local-data-dir", str(local_data_dir.resolve())])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    numba_cache_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    with log_path.open("w", encoding="utf-8") as log_handle:
        child = subprocess.Popen(
            command,
            cwd=str(repo_root),
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        root_process = psutil.Process(child.pid)
        known = {root_process.pid: root_process}
        peak_rss = 0
        peak_root_rss = 0
        peak_descendant_rss = 0
        while child.poll() is None:
            current_rss = _process_tree_rss(root_process, known)
            if current_rss > peak_rss:
                peak_rss = current_rss
                try:
                    peak_root_rss = int(root_process.memory_info().rss)
                except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
                    peak_root_rss = 0
                peak_descendant_rss = max(peak_rss - peak_root_rss, 0)
            time.sleep(RSS_POLL_INTERVAL_SEC)
        current_rss = _process_tree_rss(root_process, known)
        if current_rss > peak_rss:
            peak_rss = current_rss
            try:
                peak_root_rss = int(root_process.memory_info().rss)
            except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess):
                peak_root_rss = 0
            peak_descendant_rss = max(peak_rss - peak_root_rss, 0)
    elapsed = time.perf_counter() - started
    payload = json.loads(output_path.read_text(encoding="utf-8")) if output_path.is_file() else {}
    if child.returncode != 0 or not payload.get("ok"):
        tail = log_path.read_text(encoding="utf-8", errors="replace")[-4000:]
        raise RuntimeError(f"worker failed rc={child.returncode} repo={repo_root} engine={engine}: {payload}\n{tail}")
    return {
        "outer_elapsed_sec": elapsed,
        "peak_process_tree_rss_bytes": peak_rss,
        "peak_root_rss_bytes": peak_root_rss,
        "peak_descendant_rss_bytes": peak_descendant_rss,
        "worker_json": str(output_path),
        "worker_log": str(log_path),
        **payload,
    }


def _read_codes(path: Path) -> tuple[str, ...]:
    codes = tuple(line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    if not codes or tuple(sorted(set(codes), key=str.casefold)) != codes:
        raise ValueError(f"stock-code evidence must be non-empty, unique, and sorted: {path}")
    return codes


def _prepare_fixed_local_data(panel_path: Path, codes: Sequence[str], output_dir: Path) -> tuple[Path, dict[str, object]]:
    import pyarrow.parquet as pq

    selected = tuple(codes[:2])
    if len(selected) < 2:
        raise ValueError("fixed_rebalance evidence requires two frozen stock codes")
    table = pq.read_table(
        panel_path,
        columns=["trade_date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
        filters=[("stock_code", "in", list(selected))],
    )
    frame = table.to_pandas()
    frame["trade_date"] = frame["trade_date"].astype("datetime64[ns]")
    frame = frame.sort_values(["stock_code", "trade_date"], kind="mergesort").reset_index(drop=True)
    local_root = output_dir / "fixed_rebalance_local"
    prices_dir = local_root / "prices"
    prices_dir.mkdir(parents=True, exist_ok=True)
    files: list[dict[str, object]] = []
    for code in selected:
        stock_frame = frame.loc[frame["stock_code"].astype(str).eq(code)].reset_index(drop=True)
        if stock_frame.empty:
            raise ValueError(f"frozen panel has no fixed_rebalance data for {code}")
        path = prices_dir / f"{code}.csv"
        stock_frame.to_csv(path, index=False, lineterminator="\n")
        files.append({"stock_code": code, "path": str(path), "rows": len(stock_frame), "sha256": _sha256_file(path)})
    identity = {
        "source_panel": str(panel_path),
        "source_panel_sha256": _sha256_file(panel_path),
        "stock_codes": list(selected),
        "mysql_daily_fields_override": "amount",
        "files": files,
    }
    identity["sha256"] = _sha256_bytes(_json_bytes(identity))
    _write_json(local_root / "identity.json", identity)
    return local_root, identity


def _freeze_identity(args: argparse.Namespace) -> int:
    import pyarrow.parquet as pq

    panel_path = Path(args.panel_path).resolve()
    manifest_path = panel_path.with_suffix(".manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    prefixes = tuple(item.strip() for item in args.prefixes.split(",") if item.strip())
    codes: set[str] = set()
    parquet = pq.ParquetFile(panel_path)
    for batch in parquet.iter_batches(columns=["stock_code"], batch_size=262144):
        codes.update(str(value) for value in batch.column(0).to_pylist() if value is not None)
    all_codes = tuple(sorted(codes, key=str.casefold))
    eligible = tuple(code for code in all_codes if code.startswith(prefixes) and not code.endswith(".BJ"))
    output_dir = Path(args.output_dir)
    sets: dict[str, object] = {}
    for size in (20, 100, 500):
        selected = eligible[:size]
        path = output_dir / f"stock_codes_{size}.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(("\n".join(selected) + "\n").encode("utf-8"))
        sets[str(size)] = {"path": str(path), "count": len(selected), "sha256": _sha256_file(path)}
    identity = {
        "schema_version": 1,
        "panel_path": str(panel_path),
        "panel_size_bytes": panel_path.stat().st_size,
        "panel_sha256": _sha256_file(panel_path),
        "manifest_path": str(manifest_path),
        "manifest_sha256": _sha256_file(manifest_path),
        "manifest": manifest,
        "parquet_metadata_rows": int(parquet.metadata.num_rows),
        "symbol_count": len(all_codes),
        "eligible_prefixes": list(prefixes),
        "eligible_symbol_count": len(eligible),
        "stock_sets": sets,
    }
    identity["ok"] = all(
        (
            identity["panel_size_bytes"] > 0,
            identity["parquet_metadata_rows"] == int(manifest.get("rows") or -1),
            identity["symbol_count"] == int(manifest.get("stocks") or -1),
            len(eligible) >= 500,
        )
    )
    _write_json(output_dir / "data_identity.json", identity)
    print(json.dumps(identity, ensure_ascii=True, indent=2, sort_keys=True))
    return 0 if identity["ok"] else 1


def _compare_canonical(baseline: Mapping[str, object], candidate: Mapping[str, object]) -> dict[str, object]:
    deviations: list[dict[str, object]] = []
    base_scalars = baseline.get("scalars") if isinstance(baseline.get("scalars"), Mapping) else {}
    cand_scalars = candidate.get("scalars") if isinstance(candidate.get("scalars"), Mapping) else {}
    for name in sorted(set(base_scalars) | set(cand_scalars), key=str.casefold):
        if name == "schema_version":
            continue
        left, right = base_scalars.get(name), cand_scalars.get(name)
        if isinstance(left, (int, float)) and not isinstance(left, bool) and isinstance(right, (int, float)) and not isinstance(right, bool):
            equal = math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=10 ** -FLOAT_DECIMALS)
        else:
            equal = left == right
        if not equal:
            deviations.append({"kind": "scalar", "name": name, "baseline": left, "candidate": right})
    base_frames = baseline.get("frames") if isinstance(baseline.get("frames"), Mapping) else {}
    cand_frames = candidate.get("frames") if isinstance(candidate.get("frames"), Mapping) else {}
    for name in sorted(set(base_frames) | set(cand_frames), key=str.casefold):
        left, right = base_frames.get(name), cand_frames.get(name)
        if left is None or right is None:
            deviations.append({"kind": "frame_missing", "name": name, "baseline": left is not None, "candidate": right is not None})
            continue
        mismatched = [key for key in ("rows", "columns", "dtypes", "canonical_sha256") if left.get(key) != right.get(key)]
        if mismatched:
            deviations.append({"kind": "frame", "name": name, "mismatched": mismatched, "baseline": left, "candidate": right})
    return {"ok": not deviations, "classification": "consistent" if not deviations else "blocking", "deviations": deviations}


def _apply_deviation_ledger(
    comparison: Mapping[str, object],
    *,
    engine: str,
    baseline: Mapping[str, object],
    candidate: Mapping[str, object],
    ledger: Mapping[str, object],
) -> dict[str, object]:
    entries = ledger.get("entries") if isinstance(ledger.get("entries"), list) else []
    candidate_frames = candidate.get("frames") if isinstance(candidate.get("frames"), Mapping) else {}
    approved: list[dict[str, object]] = []
    blocking: list[dict[str, object]] = []
    for raw_deviation in comparison.get("deviations", []):
        deviation = dict(raw_deviation)
        matched = None
        for entry in entries:
            if not isinstance(entry, Mapping) or engine not in entry.get("engines", []):
                continue
            expected = entry.get("match") if isinstance(entry.get("match"), Mapping) else {}
            if any(deviation.get(key) != value for key, value in expected.items()):
                continue
            frame = candidate_frames.get(str(deviation.get("name") or ""))
            equals_name = entry.get("candidate_equals")
            if equals_name and (
                not isinstance(frame, Mapping)
                or not isinstance(candidate_frames.get(str(equals_name)), Mapping)
                or frame.get("canonical_sha256") != candidate_frames[str(equals_name)].get("canonical_sha256")
            ):
                continue
            if "candidate_rows" in entry and (
                not isinstance(frame, Mapping) or frame.get("rows") != entry.get("candidate_rows")
            ):
                continue
            if entry.get("classification") != "approved_fix" or entry.get("closed") is not True:
                continue
            matched = entry
            break
        if matched is None:
            blocking.append(deviation)
        else:
            approved.append({**deviation, "ledger_id": matched.get("id"), "classification": "approved_fix"})
    if blocking:
        classification = "blocking"
    elif approved:
        classification = "approved_fix"
    else:
        classification = "consistent"
    return {
        "ok": not blocking,
        "classification": classification,
        "approved_deviations": approved,
        "blocking_deviations": blocking,
        "raw_deviations": list(comparison.get("deviations", [])),
    }


def _common_args(args: argparse.Namespace) -> tuple[Path, Path, Path, tuple[str, ...], Path]:
    candidate_root = Path(args.candidate_root).resolve()
    baseline_root = Path(args.baseline_root).resolve()
    panel_path = Path(args.panel_path).resolve()
    codes = _read_codes(Path(args.codes_file))
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    return candidate_root, baseline_root, panel_path, codes, output_dir


def _compare_matrix(args: argparse.Namespace) -> int:
    candidate_root, baseline_root, panel_path, codes, output_dir = _common_args(args)
    engines = tuple(item.strip() for item in args.engines.split(",") if item.strip())
    if not engines or any(engine not in ENGINE_IDS for engine in engines):
        raise ValueError(f"invalid engines: {engines}")
    fixed_local_dir = None
    fixed_local_identity = None
    if "fixed_rebalance" in engines:
        fixed_local_dir, fixed_local_identity = _prepare_fixed_local_data(panel_path, codes, output_dir)
    ledger_path = Path(args.deviation_ledger).resolve()
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    if ledger.get("schema_version") != 1 or not isinstance(ledger.get("entries"), list):
        raise ValueError(f"invalid deviation ledger: {ledger_path}")
    matrix: dict[str, object] = {}
    for engine in engines:
        records = {}
        for release, repo_root in (("baseline", baseline_root), ("candidate", candidate_root)):
            records[release] = _run_worker(
                repo_root=repo_root,
                engine=engine,
                panel_path=panel_path,
                stock_codes=codes,
                start_date=args.start_date,
                end_date=args.end_date,
                strategy_module=args.strategy_module,
                n_jobs=args.n_jobs,
                output_path=output_dir / "workers" / f"{engine}_{release}.json",
                log_path=output_dir / "logs" / f"{engine}_{release}.log",
                numba_cache_dir=output_dir / "numba" / release,
                canonical=True,
                output_root=output_dir / "runtime" / release / engine,
                jit=args.jit,
                build_topn=args.build_topn,
                local_data_dir=fixed_local_dir if engine == "fixed_rebalance" else None,
            )
        raw_comparison = _compare_canonical(
            records["baseline"]["canonical_result"],
            records["candidate"]["canonical_result"],
        )
        comparison = _apply_deviation_ledger(
            raw_comparison,
            engine=engine,
            baseline=records["baseline"]["canonical_result"],
            candidate=records["candidate"]["canonical_result"],
            ledger=ledger,
        )
        matrix[engine] = {"comparison": comparison, **records}
        print(f"[{ 'OK' if comparison['ok'] else 'FAIL' }] canonical {engine}")
    report = {
        "ok": all(item["comparison"]["ok"] for item in matrix.values()),
        "schema_version": 1,
        "candidate": _release_identity(candidate_root),
        "baseline": _release_identity(baseline_root),
        "panel_path": str(panel_path),
        "stock_codes_sha256": _sha256_bytes(("\n".join(codes) + "\n").encode("utf-8")),
        "start_date": args.start_date,
        "end_date": args.end_date,
        "strategy_module": args.strategy_module,
        "deviation_ledger": {"path": str(ledger_path), "sha256": _sha256_file(ledger_path)},
        "fixed_rebalance_local_identity": fixed_local_identity,
        "matrix": matrix,
    }
    _write_json(output_dir / "canonical_matrix.json", report)
    return 0 if report["ok"] else 1


def _trimmed_mean(values: Sequence[float]) -> float:
    ordered = sorted(float(value) for value in values)
    selected = ordered[1:-1] if len(ordered) >= 3 else ordered
    return statistics.fmean(selected)


def _ratio_ci95(ratios: Sequence[float]) -> tuple[float, float] | None:
    if len(ratios) < 2:
        return None
    mean = statistics.fmean(ratios)
    df = len(ratios) - 1
    z = 1.959963984540054
    t_critical = z + (z**3 + z) / (4 * df) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * df**2)
    margin = t_critical * statistics.stdev(ratios) / math.sqrt(len(ratios))
    return mean - margin, mean + margin


def _profile_elapsed(record: Mapping[str, object]) -> float:
    profile = record.get("profile")
    return float(profile.get("elapsed_sec") or 0.0) if isinstance(profile, Mapping) else 0.0


def _stage_value(record: Mapping[str, object], names: Sequence[str]) -> float:
    profile = record.get("profile")
    timings = profile.get("stage_timings_sec") if isinstance(profile, Mapping) else None
    if not isinstance(timings, Mapping):
        return 0.0
    return sum(float(timings.get(name) or 0.0) for name in names)


def _benchmark(args: argparse.Namespace) -> int:
    candidate_root, baseline_root, panel_path, codes, output_dir = _common_args(args)
    engine = args.engine
    if engine not in ENGINE_IDS:
        raise ValueError(f"invalid engine: {engine}")
    roots = {"baseline": baseline_root, "candidate": candidate_root}
    fixed_local_dir = None
    fixed_local_identity = None
    if engine == "fixed_rebalance":
        fixed_local_dir, fixed_local_identity = _prepare_fixed_local_data(panel_path, codes, output_dir)

    def run_one(release: str, label: str) -> dict[str, object]:
        return _run_worker(
            repo_root=roots[release],
            engine=engine,
            panel_path=panel_path,
            stock_codes=codes,
            start_date=args.start_date,
            end_date=args.end_date,
            strategy_module=args.strategy_module,
            n_jobs=args.n_jobs,
            output_path=output_dir / "workers" / f"{label}.json",
            log_path=output_dir / "logs" / f"{label}.log",
            numba_cache_dir=output_dir / "numba" / release,
            canonical=False,
            output_root=output_dir / "runtime" / release,
            jit=args.jit,
            build_topn=args.build_topn,
            local_data_dir=fixed_local_dir,
        )

    for release in ("baseline", "candidate"):
        run_one(release, f"warmup_{release}")
    samples: list[dict[str, object]] = []
    for index in range(args.pairs):
        order = ("baseline", "candidate") if index % 2 == 0 else ("candidate", "baseline")
        pair = {release: run_one(release, f"pair_{index + 1:02d}_{release}") for release in order}
        samples.append({"index": index + 1, "order": list(order), **pair})
        print(f"[OK] pair {index + 1}/{args.pairs} {order[0]}->{order[1]}")
    elapsed = {release: [_profile_elapsed(pair[release]) for pair in samples] for release in roots}
    rss = {release: [float(pair[release]["peak_process_tree_rss_bytes"]) for pair in samples] for release in roots}
    ratios = [candidate / baseline for baseline, candidate in zip(elapsed["baseline"], elapsed["candidate"]) if baseline > 0]
    ci = _ratio_ci95(ratios)
    medians = {release: statistics.median(values) for release, values in elapsed.items()}
    trimmed = {release: _trimmed_mean(values) for release, values in elapsed.items()}
    rss_medians = {release: statistics.median(values) for release, values in rss.items()}
    baseline_engine_names = {
        "legacy": ("build_trade_segments", "merge_net_value"),
        "slot": ("build_trade_segments", "merge_net_value"),
        "slot_broker": ("build_trade_segments", "merge_net_value"),
        "broker": (),
        "fixed_rebalance": ("fixed_rebalance",),
    }[engine]
    baseline_decision_names = ("backtest_all_stocks", "run_signal_pipeline")
    baseline_decision = [
        _stage_value(pair["baseline"], baseline_decision_names)
        for pair in samples
    ]
    if engine == "broker":
        # The old broker timer excluded its actual-trade projection. Compare the
        # complete post-decision interval so both releases cover the same work.
        baseline_engine = [
            max(_profile_elapsed(pair["baseline"]) - decision, 0.0)
            for pair, decision in zip(samples, baseline_decision)
        ]
    else:
        baseline_engine = [
            _stage_value(pair["baseline"], baseline_engine_names)
            for pair in samples
        ]
    candidate_engine_names = (
        ("decision_build", "engine_run", "result_projection")
        if engine == "fixed_rebalance"
        else ("engine_run", "result_projection")
    )
    candidate_engine = [_stage_value(pair["candidate"], candidate_engine_names) for pair in samples]
    candidate_decision = [_stage_value(pair["candidate"], ("decision_build",)) for pair in samples]
    decision_comparable = engine != "fixed_rebalance"
    stage_values = baseline_engine + candidate_engine
    if decision_comparable:
        stage_values += baseline_decision + candidate_decision
    baseline_required_names = (
        baseline_engine_names
        if engine == "fixed_rebalance"
        else baseline_decision_names + baseline_engine_names
    )
    candidate_required_names = ("decision_build", "engine_run", "result_projection")
    stage_valid = all(value > 0 for value in stage_values) and all(
        _stage_value(pair[release], (name,)) > 0
        for pair in samples
        for release, names in (
            ("baseline", baseline_required_names),
            ("candidate", candidate_required_names),
        )
        for name in names
    )
    engine_increment = statistics.median(candidate_engine) - statistics.median(baseline_engine) if stage_valid else None
    engine_budget = max(statistics.median(baseline_engine) * 0.10, 0.020) if stage_valid else None
    formal = bool(args.formal)
    checks = {
        "sample_count": (not formal) or args.pairs >= 15,
        "elapsed_median": medians["candidate"] <= medians["baseline"] * 1.02,
        "elapsed_trimmed_mean": trimmed["candidate"] <= trimmed["baseline"] * 1.02,
        "paired_ratio_ci95": (not formal) or (ci is not None and ci[1] <= 1.02),
        "rss_median": rss_medians["candidate"] <= rss_medians["baseline"] * 1.05,
        "stage_measurements": stage_valid,
        "decision_build": stage_valid and (
            not decision_comparable
            or statistics.median(candidate_decision) <= statistics.median(baseline_decision) * 1.02
        ),
        "engine_and_projection": stage_valid and engine_increment <= engine_budget,
    }
    report = {
        "ok": all(checks.values()),
        "schema_version": 1,
        "formal": formal,
        "engine": engine,
        "checks": checks,
        "thresholds": {"elapsed_pct": 2.0, "rss_pct": 5.0, "minimum_formal_pairs": 15},
        "statistics": {
            "elapsed_sec": {release: {"median": medians[release], "mean": statistics.fmean(elapsed[release]), "trimmed_mean": trimmed[release], "stdev": statistics.stdev(elapsed[release]) if len(elapsed[release]) > 1 else 0.0, "cv": statistics.stdev(elapsed[release]) / statistics.fmean(elapsed[release]) if len(elapsed[release]) > 1 else 0.0} for release in roots},
            "paired_ratio_mean": statistics.fmean(ratios),
            "paired_ratio_ci95": list(ci) if ci is not None else None,
            "rss_bytes_median": rss_medians,
            "decision_build_sec_median": {
                "baseline": statistics.median(baseline_decision) if decision_comparable else None,
                "candidate": statistics.median(candidate_decision),
                "comparison_scope": "explicit_stage_sum" if decision_comparable else "included_in_legacy_combined_fixed_rebalance",
            } if stage_valid else None,
            "engine_and_projection_sec_median": {
                "baseline": statistics.median(baseline_engine),
                "candidate": statistics.median(candidate_engine),
                "increment": engine_increment,
                "budget": engine_budget,
                "baseline_scope": "elapsed_minus_explicit_decision" if engine == "broker" else "explicit_stage_sum",
            } if stage_valid else None,
        },
        "candidate": _release_identity(candidate_root),
        "baseline": _release_identity(baseline_root),
        "panel_path": str(panel_path),
        "stock_codes_sha256": _sha256_bytes(("\n".join(codes) + "\n").encode("utf-8")),
        "start_date": args.start_date,
        "end_date": args.end_date,
        "fixed_rebalance_local_identity": fixed_local_identity,
        "samples": samples,
    }
    _write_json(output_dir / "benchmark.json", report)
    print(f"[{ 'OK' if report['ok'] else 'FAIL' }] benchmark {engine}: checks={checks}")
    return 0 if report["ok"] else 1


def _generation_drill(args: argparse.Namespace) -> int:
    candidate_root, baseline_root, panel_path, codes, output_dir = _common_args(args)
    deployment_root = output_dir / "deployment"
    candidate_output = deployment_root / "releases" / "candidate" / "output"
    baseline_output = deployment_root / "releases" / "baseline" / "output"
    shutil.rmtree(deployment_root, ignore_errors=True)
    fixed_local_dir = None
    if args.engine == "fixed_rebalance":
        fixed_local_dir, _ = _prepare_fixed_local_data(panel_path, codes, output_dir)
    pointer = deployment_root / "current_release.json"
    _write_json_atomic(pointer, {"release": "candidate", "repo_root": str(candidate_root)})
    direct = _run_worker(
        repo_root=candidate_root,
        engine=args.engine,
        panel_path=panel_path,
        stock_codes=codes,
        start_date=args.start_date,
        end_date=args.end_date,
        strategy_module=args.strategy_module,
        n_jobs=args.n_jobs,
        output_path=output_dir / "workers" / "candidate_direct.json",
        log_path=output_dir / "logs" / "candidate_direct.log",
        numba_cache_dir=output_dir / "numba" / "candidate",
        canonical=True,
        write_outputs=True,
        output_root=candidate_output,
        kind="profile",
        jit=args.jit,
        local_data_dir=fixed_local_dir,
        build_topn=args.build_topn,
    )
    session = _run_worker(
        repo_root=candidate_root,
        engine=args.engine,
        panel_path=panel_path,
        stock_codes=codes,
        start_date=args.start_date,
        end_date=args.end_date,
        strategy_module=args.strategy_module,
        n_jobs=args.n_jobs,
        output_path=output_dir / "workers" / "candidate_session.json",
        log_path=output_dir / "logs" / "candidate_session.log",
        numba_cache_dir=output_dir / "numba" / "candidate",
        canonical=True,
        write_outputs=True,
        output_root=candidate_output,
        kind="session",
        jit=args.jit,
        local_data_dir=fixed_local_dir,
        build_topn=args.build_topn,
    )
    generation_root = candidate_output / "artifact_generations" / "v1-schema-v2"
    before_rollback = _sha256_tree(generation_root)
    _write_json_atomic(pointer, {"release": "baseline", "repo_root": str(baseline_root)})
    baseline = _run_worker(
        repo_root=baseline_root,
        engine=args.engine,
        panel_path=panel_path,
        stock_codes=codes,
        start_date=args.start_date,
        end_date=args.end_date,
        strategy_module=args.strategy_module,
        n_jobs=args.n_jobs,
        output_path=output_dir / "workers" / "baseline_rollback.json",
        log_path=output_dir / "logs" / "baseline_rollback.log",
        numba_cache_dir=output_dir / "numba" / "baseline",
        canonical=True,
        write_outputs=False,
        output_root=baseline_output,
        kind="profile",
        jit=args.jit,
        local_data_dir=fixed_local_dir,
        build_topn=args.build_topn,
    )
    after_rollback = _sha256_tree(generation_root)
    _write_json_atomic(pointer, {"release": "candidate", "repo_root": str(candidate_root)})
    current_pointer = json.loads((generation_root / "current.json").read_text(encoding="utf-8"))
    checks = {
        "direct_generation_valid": bool(direct.get("generation", {}).get("inspection", {}).get("ok")),
        "direct_scope": direct.get("generation", {}).get("inspection", {}).get("artifact_generation", {}).get("scope") == "run_result_only",
        "session_generation_valid": bool(session.get("generation", {}).get("inspection", {}).get("ok")),
        "session_scope": session.get("generation", {}).get("inspection", {}).get("artifact_generation", {}).get("scope") == "session_complete",
        "session_current": current_pointer.get("generation_id") == session.get("run_id"),
        "old_release_isolated_output": not (baseline_output / "artifact_generations" / "v1-schema-v2").exists(),
        "new_generation_unchanged_by_old_release": before_rollback == after_rollback,
        "candidate_restored": json.loads(pointer.read_text(encoding="utf-8")).get("release") == "candidate",
        "old_release_has_no_generation_reader": not (baseline_root / "backtest" / "artifacts").exists(),
    }
    report = {
        "ok": all(checks.values()),
        "schema_version": 1,
        "checks": checks,
        "candidate": _release_identity(candidate_root),
        "baseline": _release_identity(baseline_root),
        "candidate_generation_tree_sha256_before_rollback": before_rollback,
        "candidate_generation_tree_sha256_after_rollback": after_rollback,
        "candidate_current_pointer": current_pointer,
        "deployment_pointer": json.loads(pointer.read_text(encoding="utf-8")),
        "direct": direct,
        "session": session,
        "old_release_run": baseline,
        "scope_exception": "Web cache/integration rebuild excluded by the V1 backend-only D4-D5 instruction.",
    }
    _write_json(output_dir / "generation_rollback_drill.json", report)
    print(f"[{ 'OK' if report['ok'] else 'FAIL' }] generation/release rollback drill: checks={checks}")
    return 0 if report["ok"] else 1


def _add_execution_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--candidate-root", default=str(ROOT))
    parser.add_argument("--baseline-root", required=True)
    parser.add_argument("--panel-path", required=True)
    parser.add_argument("--codes-file", required=True)
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--strategy-module", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--n-jobs", type=int, default=1)
    parser.add_argument("--jit", choices=("on", "off"), default="on")
    parser.add_argument("--build-topn", action="store_true")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze = commands.add_parser("freeze", help="Freeze panel and 20/100/500 symbol identities.")
    freeze.add_argument("--panel-path", required=True)
    freeze.add_argument("--output-dir", required=True)
    freeze.add_argument("--prefixes", default="300,301,688")
    compare = commands.add_parser("compare", help="Compare canonical real-data results for the five engines.")
    _add_execution_args(compare)
    compare.add_argument("--engines", default=",".join(ENGINE_IDS))
    compare.add_argument(
        "--deviation-ledger",
        default=str(ROOT / "docs" / "architecture" / "V1_D4_DEVIATION_LEDGER_2026-07-15.json"),
    )
    benchmark = commands.add_parser("benchmark", help="Run paired real-data elapsed/RSS measurements.")
    _add_execution_args(benchmark)
    benchmark.add_argument("--engine", choices=ENGINE_IDS, default="legacy")
    benchmark.add_argument("--pairs", type=int, default=3)
    benchmark.add_argument("--formal", action="store_true")
    drill = commands.add_parser("generation-drill", help="Run direct/session generation and full old-release rollback.")
    _add_execution_args(drill)
    drill.add_argument("--engine", choices=ENGINE_IDS, default="legacy")
    worker = commands.add_parser("_worker", help=argparse.SUPPRESS)
    worker.add_argument("--kind", choices=("profile", "session"), default="profile")
    worker.add_argument("--repo-root", required=True)
    worker.add_argument("--engine", choices=ENGINE_IDS, required=True)
    worker.add_argument("--panel-path", required=True)
    worker.add_argument("--stock-codes", required=True)
    worker.add_argument("--start-date", required=True)
    worker.add_argument("--end-date", required=True)
    worker.add_argument("--strategy-module", required=True)
    worker.add_argument("--n-jobs", type=int, default=1)
    worker.add_argument("--offset-days", type=int, default=250)
    worker.add_argument("--jit", choices=("on", "off"), default="on")
    worker.add_argument("--numba-cache-dir", required=True)
    worker.add_argument("--json-out", required=True)
    worker.add_argument("--output-root", default="")
    worker.add_argument("--local-data-dir", default="")
    worker.add_argument("--canonical", action="store_true")
    worker.add_argument("--write-outputs", action="store_true")
    worker.add_argument("--build-topn", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    if args.command == "_worker":
        return _worker_main(args)
    if args.command == "freeze":
        return _freeze_identity(args)
    if args.command == "compare":
        return _compare_matrix(args)
    if args.command == "benchmark":
        return _benchmark(args)
    return _generation_drill(args)


if __name__ == "__main__":
    raise SystemExit(main())
