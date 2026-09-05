"""Capture fixed workload and owner reports for rewrite acceptance."""
from __future__ import annotations

from collections.abc import Mapping
import importlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

from .rewrite_acceptance_compare import REPORT_SCHEMA_VERSION
from .rewrite_acceptance_projection import financial_digest_from_result


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def _process_tree_memory_bytes(
    root_process: Any,
    known: dict[int, Any],
    *,
    metric: str,
) -> int:
    try:
        descendants = root_process.children(recursive=True)
    except Exception:
        descendants = []
    for process in descendants:
        known[process.pid] = process
    total = 0
    for pid, process in list(known.items()):
        try:
            if metric == "rss":
                value = process.memory_info().rss
            else:
                full_info = process.memory_full_info()
                value = getattr(full_info, metric, None)
                if value is None and metric == "wset":
                    value = process.memory_info().rss
            if value is not None:
                total += int(value)
        except Exception:
            known.pop(pid, None)
    return total


def _capture_offline_sample() -> dict[str, object]:
    helper_root = str(Path(__file__).resolve().parents[1])
    sample_path = Path(tempfile.gettempdir()) / (
        f"rewrite_acceptance_sample_{os.getpid()}_{time.time_ns()}.json"
    )
    script = f"""
import json
import sys
from pathlib import Path
sys.path.append({helper_root!r})
from app.offline_smoke_service import run_offline_smoke_backtest
from tools.rewrite_acceptance import financial_digest_from_result

run = run_offline_smoke_backtest(profile_timing=True, artifact_policy="full")
digest, payload = financial_digest_from_result(run.result)
Path({str(sample_path)!r}).write_text(json.dumps({{
    "financial_digest": digest,
    "financial_payload": payload,
    "backtest_wall_sec": float(run.backtest_elapsed_sec or 0.0),
}}, ensure_ascii=True, sort_keys=True))
print("REWRITE_ACCEPTANCE_SAMPLE_READY")
"""
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    started = time.perf_counter()
    process = subprocess.Popen(
        [sys.executable, "-c", script],
        cwd=str(Path.cwd()),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        import psutil

        root_process = psutil.Process(process.pid)
        known_processes = {root_process.pid: root_process}
    except Exception:
        root_process = None
        known_processes = {}
    peak_rss = 0
    peak_wset = 0
    peak_uss = 0
    while True:
        if root_process is not None:
            peak_rss = max(
                peak_rss,
                _process_tree_memory_bytes(root_process, known_processes, metric="rss"),
            )
            peak_wset = max(
                peak_wset,
                _process_tree_memory_bytes(root_process, known_processes, metric="wset"),
            )
            peak_uss = max(
                peak_uss,
                _process_tree_memory_bytes(root_process, known_processes, metric="uss"),
            )
        return_code = process.poll()
        if return_code is not None:
            break
        time.sleep(0.01)
    stdout, stderr = process.communicate()
    if root_process is not None:
        peak_rss = max(
            peak_rss,
            _process_tree_memory_bytes(root_process, known_processes, metric="rss"),
        )
        peak_wset = max(
            peak_wset,
            _process_tree_memory_bytes(root_process, known_processes, metric="wset"),
        )
        peak_uss = max(
            peak_uss,
            _process_tree_memory_bytes(root_process, known_processes, metric="uss"),
        )
    try:
        if return_code != 0:
            raise RuntimeError(
                "offline acceptance sample failed: "
                f"returncode={return_code} stderr={stderr[-2000:]}"
            )
        if "REWRITE_ACCEPTANCE_SAMPLE_READY" not in stdout.splitlines():
            raise RuntimeError(
                "offline acceptance sample produced no result marker: "
                f"{stdout[-2000:]}"
            )
        sample = json.loads(sample_path.read_text(encoding="utf-8"))
        if not isinstance(sample, dict):
            raise RuntimeError("offline acceptance sample payload must be an object")
        sample["wall_sec"] = float(time.perf_counter() - started)
        sample["peak_rss_bytes"] = int(peak_rss)
        sample["peak_working_set_bytes"] = int(peak_wset)
        sample["peak_uss_bytes"] = int(peak_uss)
        return sample
    finally:
        sample_path.unlink(missing_ok=True)


def capture_offline_report(
    output_path: Path,
    *,
    paired_runs: int = 15,
    warmup_runs: int = 1,
) -> dict[str, object]:
    """Run the fixed token-free workload and write a paired report."""
    if int(paired_runs) < 1 or int(warmup_runs) < 0:
        raise ValueError("paired_runs must be >= 1 and warmup_runs must be >= 0")
    for _ in range(int(warmup_runs)):
        _capture_offline_sample()
    samples = [_capture_offline_sample() for _ in range(int(paired_runs))]
    digests = [str(sample.get("financial_digest") or "") for sample in samples]
    if not digests or any(not digest for digest in digests):
        raise RuntimeError("offline acceptance samples must contain financial digests")
    first = samples[0]
    report: dict[str, object] = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "status": "captured",
        "identity": {
            "dataset": "app.offline_smoke_service.embedded",
            "strategy_module": "strategy_library.builtin.offline_smoke",
            "python": sys.version.split()[0],
            "platform": sys.platform,
        },
        "workload": {
            "case": "offline_smoke",
            "mode": "curve",
            "engine": "legacy",
            "start_time": "20250102",
            "end_time": "20250331",
            "offset_days": 0,
            "artifact_policy": "full",
            "kernel_threads": 1,
        },
        "measurement_protocol": {
            "paired_runs": int(paired_runs),
            "warmup_runs": int(warmup_runs),
            "wall_clock": "subprocess_process_tree",
            "rss": "peak_process_tree_rss",
            "working_set": "peak_process_tree_wset",
            "private_memory": "peak_process_tree_uss",
            "statistic": "median",
        },
        "owners": {
            "strategy_library.builtin.offline_smoke": {
                "owner": "strategy_library.builtin.offline_smoke",
                "financial_digest": digests[0],
                "financial_digest_samples": digests,
                "digest_stable": len(set(digests)) == 1,
                "financial_payload": first.get("financial_payload"),
                "performance": {
                    "wall_sec_samples": [float(sample.get("wall_sec") or 0.0) for sample in samples],
                    "backtest_wall_sec_samples": [
                        float(sample.get("backtest_wall_sec") or 0.0)
                        for sample in samples
                    ],
                    "peak_rss_bytes_samples": [
                        int(sample.get("peak_rss_bytes") or 0)
                        for sample in samples
                    ],
                    "peak_working_set_bytes_samples": [
                        int(sample.get("peak_working_set_bytes") or 0)
                        for sample in samples
                    ],
                    "peak_uss_bytes_samples": [
                        int(sample.get("peak_uss_bytes") or 0)
                        for sample in samples
                    ],
                },
            }
        },
    }
    _write_json(output_path, report)
    return report


def _prepare_fixed_owner_assets(smoke: Any, fixture: Any, target_weights: Mapping[object, object]) -> None:
    import pandas as pd

    source_path = fixture.sample_dir / "prices" / f"{fixture.stock_codes[0]}.csv"
    source = pd.read_csv(source_path)
    for index, raw_code in enumerate(
        sorted(
            {str(code).strip().upper() for code in target_weights if str(code).strip()},
            key=str.casefold,
        )
    ):
        path = fixture.sample_dir / "prices" / f"{raw_code}.csv"
        if path.is_file():
            continue
        asset = smoke._build_market_frame(
            source,
            code=raw_code,
            scale=0.9 + (index % 11) * 0.02,
        )
        for column in (
            "pre_close",
            "pct_chg",
            "net_mf_amount",
            "net_amount",
            "net_amount_rate",
        ):
            if column in source.columns:
                asset[column] = source[column].to_numpy(copy=True)
        asset.to_csv(path, index=False)


def capture_owner_report(
    output_path: Path,
    *,
    include_web: bool = True,
    start: str = "20250102",
    end: str = "20250331",
) -> dict[str, object]:
    """Run every active strategy owner once and record exact digests."""
    import contextlib
    import os as capture_os
    import tempfile

    import app.offline_smoke_service as offline_smoke_service
    import config.app_config as app_config_module
    from config import apply_config_overrides, get_config
    from core.execution_policy import get_execution_policy
    from runtime_lifecycle.reset import reset_runtime_state
    from strategies.api import load_strategy_descriptor
    from backtest.orchestration import run_backtest

    smoke = importlib.import_module("tools.strategy_backtest_smoke")
    sample_dir = Path(tempfile.mkdtemp(prefix="rewrite_owner_capture_"))
    output_root = sample_dir / "runs"
    records: dict[str, dict[str, object]] = {}
    try:
        fixture = smoke.prepare_smoke_fixture(sample_dir)
        offline_smoke_service.build_offline_smoke_panel(sample_dir, sample_dir / "panel.parquet")
        targets = smoke.discover_strategy_library_targets([smoke.DEFAULT_STRATEGY_DIR])
        if include_web:
            targets.extend(smoke.discover_web_strategy_targets(smoke.DEFAULT_WEB_STRATEGY_DIR))
        targets = sorted(targets, key=lambda item: item.name.casefold())
        for target in targets:
            owner = str(target.name)
            started = time.perf_counter()
            base_env = smoke._build_env(
                sample_dir,
                output_root,
                target=target,
                start=start,
                end=end,
                stock_code=fixture.stock_codes[0],
            )
            try:
                with smoke.temporary_env(base_env), smoke.patched_board_member_source(fixture.board_member_dict):
                    reset_runtime_state(clear_strategy_cache=True)
                    descriptor = load_strategy_descriptor(
                        target.path if target.kind == "web" else target.module,
                        reload_module=True,
                    )
                    strategy = descriptor.strategy
                    meta = getattr(strategy, "STRATEGY_META", {})
                    mode = str(
                        meta.get("execution_mode", "panel") if isinstance(meta, Mapping) else "panel"
                    ).strip().casefold()
                    if mode not in {"panel", "single", "fixed_rebalance"}:
                        raise ValueError(f"unsupported execution_mode={mode!r}")
                    if mode == "fixed_rebalance":
                        target_weights = meta.get("target_weights", {}) if isinstance(meta, Mapping) else {}
                        if not isinstance(target_weights, Mapping) or not target_weights:
                            raise ValueError("fixed_rebalance target_weights are missing")
                        _prepare_fixed_owner_assets(smoke, fixture, target_weights)
                    engine = "fixed_rebalance" if mode == "fixed_rebalance" else "legacy"
                    cfg = apply_config_overrides(
                        get_config(reload=True),
                        {
                            "strategy.module": target.module,
                            "backtest.start_time": start,
                            "backtest.end_time": end,
                            "backtest.offset_days": 0,
                            "mysql.daily_fields": smoke.DAILY_FIELDS,
                            "panel.source": "parquet",
                            "panel.path": str((sample_dir / "panel.parquet").resolve()),
                            "run.compute_metrics": True,
                            "run.run_mode": "single" if mode == "single" else "curve",
                            "run.plot_net_value": False,
                            "run.clear_outputs": False,
                            "run.clear_all_tables": False,
                            "run.quiet": True,
                            "run.check_trade_calendar": False,
                            "run.pydantic_validate": True,
                            "run.pydantic_validate_sample": 50,
                            "performance.state_machine_jit": False,
                            "performance.net_value_jit": False,
                            "portfolio.engine": engine,
                        },
                    )
                    if mode == "fixed_rebalance":
                        cfg = apply_config_overrides(
                            cfg,
                            {
                                "fixed_rebalance.target_weights": json.dumps(
                                    meta["target_weights"],
                                    ensure_ascii=True,
                                    sort_keys=True,
                                ),
                                "fixed_rebalance.symbol_type": str(meta.get("symbol_type", "etf")),
                                "fixed_rebalance.rebalance_frequency": str(
                                    meta.get("rebalance_frequency", "month_start")
                                ),
                                "fixed_rebalance.rebalance_dates": json.dumps(
                                    meta.get("rebalance_dates", []),
                                    ensure_ascii=True,
                                ),
                            },
                        )
                    with app_config_module.config_cache_scope(cfg):
                        with open(capture_os.devnull, "w", encoding="utf-8") as sink:
                            with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                                result = run_backtest(
                                    start,
                                    end,
                                    cfg=cfg,
                                    spec=descriptor.spec,
                                    execution_policy=get_execution_policy(cfg),
                                    risk_cfg=descriptor.risk_control,
                                    stock_code_list=fixture.stock_codes,
                                    strategy=strategy,
                                    strategy_descriptor=descriptor,
                                    artifact_policy="full",
                                )
                    digest, financial_payload = financial_digest_from_result(result)
                    metrics = getattr(getattr(result, "payload", None), "metrics", None)
                    records[owner] = {
                        "owner": owner,
                        "module": target.module,
                        "mode": mode,
                        "status": "completed" if getattr(metrics, "final_net_value", None) is not None else "no_signal",
                        "financial_digest": digest,
                        "financial_digest_samples": [digest],
                        "digest_stable": True,
                        "financial_payload": financial_payload,
                        "duration_sec": float(time.perf_counter() - started),
                    }
            except Exception as exc:
                records[owner] = {
                    "owner": owner,
                    "module": target.module,
                    "status": "failed",
                    "financial_digest": "",
                    "digest_stable": False,
                    "duration_sec": float(time.perf_counter() - started),
                    "error": f"{type(exc).__name__}: {exc}",
                }
            finally:
                reset_runtime_state(clear_strategy_cache=True)
    finally:
        shutil.rmtree(sample_dir, ignore_errors=True)

    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "status": "captured",
        "identity": {
            "dataset": "tools.strategy_backtest_smoke.deterministic_fixture",
            "strategy_owner_source": "strategy_library_and_web_strategy_library",
            "python": sys.version.split()[0],
            "platform": sys.platform,
        },
        "workload": {
            "case": "strategy_owner_local_fixture",
            "start_time": str(start),
            "end_time": str(end),
            "include_web": bool(include_web),
            "artifact_policy": "full",
            "performance_scope": "financial_only",
        },
        "owners": records,
    }
    _write_json(output_path, report)
    return report


__all__ = ["capture_offline_report", "capture_owner_report"]
