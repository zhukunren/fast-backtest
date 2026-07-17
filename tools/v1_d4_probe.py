"""Single-release probe implementation for the V1 D4 evidence harness."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, is_dataclass
import hashlib
import json
import os
from pathlib import Path
import statistics
import sys
import time

import pandas as pd

try:
    from tools.v1_d4_protocol import frame_mapping_snapshot, frame_snapshot, release_result_snapshot
except ModuleNotFoundError:
    from v1_d4_protocol import (  # type: ignore[no-redef]
        frame_mapping_snapshot,
        frame_snapshot,
        release_result_snapshot,
    )


ROOT = Path(__file__).resolve().parents[1]
_LEGACY_TIMING_BRIDGE: dict[str, float] = {}
_LEGACY_TIMING_BRIDGE_INSTALLED = False


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_json(payload: object) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    files = sorted(
        (path for path in Path(root).rglob("*") if path.is_file()),
        key=lambda path: path.as_posix().casefold(),
    )
    for path in files:
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def split_csv(raw: object) -> tuple[str, ...]:
    return tuple(item for item in (part.strip() for part in str(raw or "").split(",")) if item)


def strategy_module(raw: str) -> str:
    text = str(raw).strip().replace("\\", "/")
    if text.endswith(".py"):
        text = text[:-3]
    return text.replace("/", ".")


def strategy_path(repo_root: Path, raw: str) -> Path:
    text = str(raw).strip().replace("\\", "/")
    relative = Path(text if text.endswith(".py") else text.replace(".", "/") + ".py")
    return (Path(repo_root) / relative).resolve()


def _safe_config_value(value: object) -> object:
    if is_dataclass(value):
        value = asdict(value)
    if isinstance(value, dict):
        return {
            str(key): _safe_config_value(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]).casefold())
            if not any(token in str(key).casefold() for token in ("password", "secret", "token"))
        }
    if isinstance(value, (list, tuple)):
        return [_safe_config_value(item) for item in value]
    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _selected_config_payload(cfg: object) -> dict[str, object]:
    sections = (
        "backtest",
        "fixed_rebalance",
        "joblib",
        "panel",
        "performance",
        "portfolio",
        "run",
        "strategy",
        "trade_constraints",
        "transaction_cost",
    )
    return {name: _safe_config_value(getattr(cfg, name, None)) for name in sections}


def _activate_repo(repo_root: Path) -> None:
    repo_root = Path(repo_root).resolve()
    os.chdir(repo_root)
    sys.path[:] = [item for item in sys.path if Path(item or ".").resolve() != ROOT.resolve()]
    sys.path.insert(0, str(repo_root))


def _configure_environment(args) -> None:
    output_root = Path(args.run_output_root).resolve()
    values = {
        "PORTFOLIO_ENGINE": args.engine,
        "STRATEGY_MODULE": strategy_module(args.strategy),
        "PRICE_PANEL_SOURCE": "parquet",
        "PRICE_PANEL_PATH": str(Path(args.panel_path).resolve()),
        "PRICE_PANEL_BATCH_CODES": "0",
        "PRICE_PANEL_READ_WORKERS": "1",
        "PRICE_PANEL_INJECT_MARKET_RANK": "1",
        "N_JOBS": "1",
        "OFFSET_DAYS": "0",
        "RUN_MODE": "curve",
        "RUN_QUIET": "1",
        "PROFILE_TIMING": "1",
        "FAST_PIPELINE": "1",
        "PLOT_NET_VALUE": "0",
        "CLEAR_OUTPUTS": "0",
        "CLEAR_ALL_TABLES": "0",
        "FIXED_REBALANCE_TARGET_WEIGHTS": args.fixed_weights,
        "FIXED_REBALANCE_SYMBOL_TYPE": "stock",
        "FIXED_REBALANCE_FREQUENCY": "month_start",
        "LOCAL_DATA_DIR": str(output_root / "local_data"),
        "SIGNAL_DATA_DIR": str(output_root / "signal_data"),
        "STOCK_DATA_DIR": str(output_root / "stock_data"),
        "TRADE_DATA_DIR": str(output_root / "trade_data"),
        "RETURN_DATE_DIR": str(output_root / "return_date"),
        "RETURN_DATE_WITH_RETURNS_DIR": str(output_root / "return_date_with_returns"),
        "NET_VALUE_UNIQUE_DATE_DIR": str(output_root / "net_value_unique_date"),
    }
    os.environ.update(values)


def _build_config(args):
    from config import apply_config_overrides, get_config

    cfg = get_config(reload=True)
    overrides: dict[str, object] = {
        "backtest.start_time": args.start_date,
        "backtest.end_time": args.end_date,
        "joblib.n_jobs": 1,
        "mysql.daily_fields": (),
        "panel.batch_codes": 0,
        "panel.inject_market_rank": True,
        "panel.path": str(Path(args.panel_path).resolve()),
        "panel.read_workers": 1,
        "panel.source": "parquet",
        "portfolio.engine": args.engine,
        "run.fast_pipeline": True,
        "run.plot_net_value": False,
        "run.profile_timing": True,
        "run.quiet": True,
        "strategy.module": strategy_module(args.strategy),
    }
    return apply_config_overrides(cfg, overrides)


def _read_input_panel(args, *, cfg: object) -> pd.DataFrame:
    from data.market_panel import read_price_panel

    return read_price_panel(
        split_csv(args.stock_codes),
        source="parquet",
        start_date=args.start_date,
        end_date=args.end_date,
        path=Path(args.panel_path),
        cfg=cfg,
    )


def _prepare_fixed_local_prices(args, panel: pd.DataFrame) -> dict[str, pd.DataFrame]:
    prices_dir = Path(args.run_output_root).resolve() / "local_data" / "prices"
    prices_dir.mkdir(parents=True, exist_ok=True)
    required = ["trade_date", "stock_code", "open", "high", "low", "close", "volume"]
    missing = [column for column in required if column not in panel.columns]
    if missing:
        raise ValueError(f"fixed-rebalance input panel is missing columns: {missing}")
    frames: dict[str, pd.DataFrame] = {}
    for code in sorted(split_csv(args.stock_codes), key=str.casefold):
        frame = panel.loc[panel["stock_code"].astype(str).str.upper().eq(code), required].copy()
        frame = frame.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        if frame.empty:
            raise ValueError(f"fixed-rebalance input panel has no rows for {code}")
        frame.to_csv(prices_dir / f"{code}.csv", index=False)
        frames[code] = frame
    return frames


def _input_snapshot(args, *, cfg: object) -> dict[str, object]:
    panel = _read_input_panel(args, cfg=cfg)
    if args.engine != "fixed_rebalance":
        return frame_snapshot(panel)
    return frame_mapping_snapshot(_prepare_fixed_local_prices(args, panel))


def _run_backtest(args, *, cfg: object):
    from core.execution_policy import get_execution_policy
    from core.strategy_spec import get_strategy_risk_config, get_strategy_spec
    from runtime_lifecycle.reset import reset_runtime_state
    from strategies import load_strategy

    reset_runtime_state(clear_strategy_cache=True)
    strategy = load_strategy(cfg.strategy.module)
    spec = get_strategy_spec(module=strategy)
    kwargs = {
        "trade_func": strategy.trade_function,
        "cfg": cfg,
        "spec": spec,
        "execution_policy": get_execution_policy(cfg),
        "risk_cfg": get_strategy_risk_config(module=strategy),
        "stock_code_list": split_csv(args.stock_codes),
        "strategy": strategy,
        "run_id": f"v1_d4_{args.release_name}_{args.engine}",
    }
    try:
        from backtest.orchestration import run_backtest
    except ImportError:
        import backtest.portfolio_runner as legacy_runner

        global _LEGACY_TIMING_BRIDGE_INSTALLED
        if _LEGACY_TIMING_BRIDGE_INSTALLED:
            _LEGACY_TIMING_BRIDGE.clear()
        else:
            _install_legacy_timing_bridge(legacy_runner, engine_id=args.engine)
        return legacy_runner.run_portfolio_backtest_result(
            args.start_date,
            args.end_date,
            **kwargs,
        )
    return run_backtest(args.start_date, args.end_date, **kwargs)


def _install_legacy_timing_bridge(legacy_runner, *, engine_id: str) -> None:
    global _LEGACY_TIMING_BRIDGE_INSTALLED
    _LEGACY_TIMING_BRIDGE.clear()
    route_name = "_run_fixed_rebalance_mode" if engine_id == "fixed_rebalance" else "_run_curve_mode"
    route_original = getattr(legacy_runner.PortfolioBacktestRunner, route_name)
    if engine_id == "fixed_rebalance":
        import backtest.fixed_rebalance_runner as fixed_runner

        engine_owner = fixed_runner
        engine_name = "run_static_allocation_backtest"
    else:
        engine_owner = legacy_runner.PortfolioStageRunner
        engine_name = "run"
    engine_original = getattr(engine_owner, engine_name)

    def measured_engine(*call_args, **call_kwargs):
        _LEGACY_TIMING_BRIDGE["engine_started_at"] = time.perf_counter()
        try:
            return engine_original(*call_args, **call_kwargs)
        finally:
            _LEGACY_TIMING_BRIDGE["engine_finished_at"] = time.perf_counter()

    def measured_route(*call_args, **call_kwargs):
        _LEGACY_TIMING_BRIDGE["route_started_at"] = time.perf_counter()
        try:
            return route_original(*call_args, **call_kwargs)
        finally:
            _LEGACY_TIMING_BRIDGE["route_finished_at"] = time.perf_counter()

    setattr(engine_owner, engine_name, measured_engine)
    setattr(legacy_runner.PortfolioBacktestRunner, route_name, measured_route)

    import backtest.reporting.artifact_outputs as artifact_outputs

    artifact_original = artifact_outputs.write_portfolio_artifact_outputs

    def measured_artifact(*call_args, **call_kwargs):
        started = time.perf_counter()
        try:
            return artifact_original(*call_args, **call_kwargs)
        finally:
            elapsed = time.perf_counter() - started
            _LEGACY_TIMING_BRIDGE["artifact_projection"] = elapsed
            _LEGACY_TIMING_BRIDGE["artifact_calls"] = (
                _LEGACY_TIMING_BRIDGE.get("artifact_calls", 0.0) + 1.0
            )

    artifact_outputs.write_portfolio_artifact_outputs = measured_artifact
    _LEGACY_TIMING_BRIDGE_INSTALLED = True


def _timing_snapshot(result: object, *, engine_id: str) -> dict[str, object]:
    raw_timings = getattr(result, "timings_sec", None)
    if not isinstance(raw_timings, Mapping):
        accessor = getattr(result, "stage_timings_or_empty", None)
        raw_timings = accessor() if callable(accessor) else {}
    timings = {
        str(name): float(value)
        for name, value in sorted(dict(raw_timings or {}).items(), key=lambda pair: str(pair[0]).casefold())
    }
    duration = float(getattr(result, "duration_sec", 0.0) or 0.0)
    current = hasattr(result, "request") and hasattr(result, "payload")
    artifact_projection = timings.get("artifact_projection")
    if current:
        decision_build = timings.get("decision_build")
        engine_and_projection = sum(
            timings.get(name, 0.0) for name in ("engine_run", "result_projection")
        )
        stage_comparable = bool(
            decision_build is not None
            and decision_build > 0.0
            and engine_and_projection > 0.0
        )
    else:
        route_started = _LEGACY_TIMING_BRIDGE.get("route_started_at", 0.0)
        engine_started = _LEGACY_TIMING_BRIDGE.get("engine_started_at", 0.0)
        engine_finished = _LEGACY_TIMING_BRIDGE.get("engine_finished_at", 0.0)
        route_finished = _LEGACY_TIMING_BRIDGE.get("route_finished_at", 0.0)
        decision_build = engine_started - route_started
        engine_and_projection = route_finished - engine_started
        artifact_projection = _LEGACY_TIMING_BRIDGE.get("artifact_projection")
        stage_comparable = bool(
            route_started < engine_started < engine_finished <= route_finished
        )
    return {
        "runtime_duration_sec": duration,
        "stage_timings_sec": timings,
        "logical_stages_sec": {
            "decision_build": decision_build,
            "engine_and_result_projection": engine_and_projection,
            "artifact_projection": artifact_projection,
        },
        "stage_comparable": stage_comparable,
    }


def _average_profiles(
    profiles: list[dict[str, object]],
    *,
    artifact_elapsed: float,
) -> dict[str, object]:
    if not profiles:
        raise ValueError("D4 probe requires at least one measurement iteration")
    stage_names = ("decision_build", "engine_and_result_projection")
    averaged_stages = {
        name: float(
            statistics.fmean(
                float(profile["logical_stages_sec"][name]) for profile in profiles
            )
        )
        for name in stage_names
    }
    averaged_stages["artifact_projection"] = artifact_elapsed
    return {
        "runtime_duration_sec": float(
            statistics.fmean(float(profile["runtime_duration_sec"]) for profile in profiles)
        ),
        "logical_stages_sec": averaged_stages,
        "stage_comparable": all(bool(profile["stage_comparable"]) for profile in profiles),
        "backtest_call_elapsed_sec": float(
            statistics.fmean(float(profile["backtest_call_elapsed_sec"]) for profile in profiles)
        ),
        "measurement_iterations": len(profiles),
        "measurement_samples": [
            {
                "runtime_duration_sec": profile["runtime_duration_sec"],
                "logical_stages_sec": profile["logical_stages_sec"],
                "backtest_call_elapsed_sec": profile["backtest_call_elapsed_sec"],
            }
            for profile in profiles
        ],
    }


def _write_probe_artifacts(args, *, cfg: object, result: object) -> float:
    from config import apply_config_overrides

    artifact_cfg = apply_config_overrides(cfg, {"run.fast_pipeline": False})
    output_root = Path(args.run_output_root).resolve()
    before_hash = _tree_hash(output_root)
    started = time.perf_counter()
    if hasattr(result, "request") and hasattr(result, "payload"):
        from backtest.artifacts import write_run_result_artifacts

        snapshot = write_run_result_artifacts(
            cfg=artifact_cfg,
            result=result,
            defer_publish=False,
        )
        if snapshot is None:
            raise RuntimeError("candidate artifact writer did not publish a generation")
    else:
        from backtest.reporting.artifact_outputs import write_portfolio_artifact_outputs

        write_portfolio_artifact_outputs(cfg=artifact_cfg, artifacts=getattr(result, "artifacts", None))
    elapsed = time.perf_counter() - started
    if _tree_hash(output_root) == before_hash:
        raise RuntimeError("artifact writer did not change the isolated output tree")
    return elapsed


def run_probe(args) -> int:
    repo_root = Path(args.repo_root).resolve()
    _activate_repo(repo_root)
    _configure_environment(args)
    cfg = _build_config(args)
    input_snapshot = _input_snapshot(args, cfg=cfg)
    profiles: list[dict[str, object]] = []
    result_snapshots: list[dict[str, object]] = []
    result = None
    for _ in range(args.internal_warmup_iterations):
        _run_backtest(args, cfg=cfg)
    for _ in range(args.measurement_iterations):
        started = time.perf_counter()
        result = _run_backtest(args, cfg=cfg)
        call_elapsed = time.perf_counter() - started
        iteration_profile = _timing_snapshot(result, engine_id=args.engine)
        iteration_profile["backtest_call_elapsed_sec"] = call_elapsed
        profiles.append(iteration_profile)
        result_snapshots.append(release_result_snapshot(result, engine_id=args.engine))
    if result is None:
        raise ValueError("D4 probe did not execute any measurement iteration")
    artifact_elapsed = _write_probe_artifacts(args, cfg=cfg, result=result)
    profile = _average_profiles(profiles, artifact_elapsed=artifact_elapsed)
    result_hashes = {_sha256_json(snapshot) for snapshot in result_snapshots}
    if len(result_hashes) != 1:
        raise RuntimeError("D4 probe result changed across measurement iterations")
    profile["deterministic_within_probe"] = True
    profile["internal_warmup_iterations"] = args.internal_warmup_iterations
    payload = {
        "release_name": args.release_name,
        "engine_id": args.engine,
        "repo_root": str(repo_root),
        "input_identity": {
            "behavior_config_sha256": _sha256_json(_selected_config_payload(cfg)),
            "input_frame": input_snapshot,
            "panel_sha256": args.panel_sha256,
            "strategy_sha256": _sha256_file(strategy_path(repo_root, args.strategy)),
        },
        "profile": profile,
        "result": result_snapshots[-1],
    }
    output = Path(args.probe_output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
    return 0


__all__ = ["run_probe", "split_csv", "strategy_module", "strategy_path"]
