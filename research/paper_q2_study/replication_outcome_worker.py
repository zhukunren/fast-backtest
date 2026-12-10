"""One independently replicated outcome; frozen runtime imports and exact task bindings."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1048576), b""):
            digest.update(chunk)
    return digest.hexdigest()


def json_hash(value) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def normalized(value):
    import numpy as np
    import pandas as pd

    if isinstance(value, pd.DataFrame):
        return {
            "columns": list(value.columns),
            "rows": normalized(value.astype(object).where(value.notna(), None).values.tolist()),
        }
    if isinstance(value, dict):
        return {str(key): normalized(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [normalized(item) for item in value]
    if isinstance(value, np.ndarray):
        return normalized(value.tolist())
    if isinstance(value, np.generic):
        return normalized(value.item())
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value is pd.NA or value is pd.NaT:
        return None
    return value


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--study-root", type=Path, required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--window", required=True)
    parser.add_argument("--input", choices=("primary",), default="primary")
    parser.add_argument("--run-name", default="run_01")
    parser.add_argument("--output-root", type=Path)
    parser.add_argument("--reference-preflight", action="store_true")
    args = parser.parse_args()
    root = args.study_root.resolve()
    protocol = read(root / "formal/protocol.json")
    protocol_hash = json_hash(protocol)
    if protocol_hash != (root / "formal/protocol.sha256").read_text().strip():
        raise ValueError("protocol changed")
    started_utc = datetime.now(timezone.utc)
    manifest_path = root / "formal/candidate_manifest.json"
    manifest = read(manifest_path)
    judgments_path = root / "formal/judgments_locked.json"
    judgments = read(judgments_path)
    if manifest["protocol_sha256"] != protocol_hash or judgments["protocol_sha256"] != protocol_hash:
        raise ValueError("protocol binding mismatch")
    if judgments["candidate_manifest_sha256"] != file_hash(manifest_path):
        raise ValueError("candidate set changed after scoring")
    if datetime.fromisoformat(judgments["locked_at_utc"]) >= started_utc:
        raise ValueError("score lock must precede outcomes")
    candidate = next(row for row in manifest["candidates"] if row["id"] == args.candidate)
    if (
        candidate["assembly_status"] != "completed"
        or file_hash(Path(candidate["source_path"])) != candidate["source_sha256"]
    ):
        raise ValueError("candidate source missing or changed")
    window = next(row for row in protocol["execution"]["windows"] if row["id"] == args.window)
    if args.reference_preflight:
        input_identity = read(root / "formal/amendments/warmup_coverage_01.json")["inputs"][args.input]
    else:
        expected_worker = protocol["code_sha256"]["tools/paper_q2_study/replication_outcome_worker.py"]
        if file_hash(Path(__file__)) != expected_worker:
            raise ValueError("outcome implementation changed after protocol freeze")
        input_identity = protocol["inputs"][args.input]
    data_dir = Path(input_identity["directory"])
    if file_hash(data_dir / "stock_daily.parquet") != input_identity["price_sha256"]:
        raise ValueError("input identity mismatch")
    core = Path(protocol["source"]["source_root"])
    installed = core / "strategy_library/generated" / Path(candidate["source_path"]).name
    if installed.exists():
        if file_hash(installed) != candidate["source_sha256"]:
            raise ValueError("candidate overlay mismatch")
    else:
        with installed.open("xb") as handle:
            handle.write(Path(candidate["source_path"]).read_bytes())
    output_base = args.output_root.resolve() if args.output_root else root / "formal/outcomes"
    output = output_base / args.input / args.window / args.candidate / args.run_name
    output.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(core))
    os.chdir(core)
    os.environ.update(
        {
            "LOCAL_DATA_DIR": str(data_dir),
            "STOCK_BASIC_PATH": str(data_dir / "stock_basic.csv"),
            "TRADE_CALENDAR_PATH": str(data_dir / "trade_calendar.csv"),
            "PRICE_PANEL_SOURCE": "parquet",
            "PRICE_PANEL_PATH": str(data_dir / "stock_daily.parquet"),
            "BENCHMARK_CODE": "999999.SH",
            "BENCHMARK_SOURCE_CODES": "999999.SH",
            "RUN_QUIET": "1",
            "PLOT_NET_VALUE": "0",
            "CLEAR_ALL_TABLES": "0",
            "KERNEL_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "NUMEXPR_NUM_THREADS": "1",
            "NUMBA_NUM_THREADS": "1",
        }
    )
    record = {
        "schema_version": 1,
        "role": "reference_execution_preflight" if args.reference_preflight else "independent_replication",
        "candidate_id": args.candidate,
        "family_id": candidate["family_id"],
        "block_id": candidate.get("block_id"),
        "generator_id": candidate["generator_id"],
        "window": window,
        "input": args.input,
        "protocol_sha256": protocol_hash,
        "semantic_contract_sha256": protocol.get("semantic_contract_sha256"),
        "judgments_lock_sha256": file_hash(judgments_path),
        "candidate_source_sha256": candidate["source_sha256"],
        "input_sha256": input_identity["price_sha256"],
        "core_git_head": protocol["source"]["git_head"],
        "worker_source_sha256": file_hash(Path(__file__)),
        "started_at_utc": started_utc.isoformat(),
        "status": "not_run",
        "metrics": None,
        "objective": None,
    }
    evaluation_started = time.perf_counter()
    try:
        import psutil

        record["available_memory_bytes_at_start"] = psutil.virtual_memory().available
        if record["available_memory_bytes_at_start"] < protocol["measurement"]["minimum_available_memory_bytes"]:
            record["status"] = "deferred_resource"
            return 2
        import pandas as pd

        from app.backtest_session_service import run_backtest_session
        from app.runtime_request import SessionRequest
        from config import apply_config_overrides, get_config
        from strategies.api import load_strategy_descriptor
        from strategies.authoring.behavioral import BehavioralProbeInputs, probe_strategy_behavior
        from tools.agent_strategy_backtest import (
            _metrics_from_result,
            build_backtest_overrides,
            evaluate_objective,
            run_static_check,
        )

        check_start = time.perf_counter()
        static = run_static_check(installed, profile="draft")
        (output / "static_check.json").write_text(
            json.dumps(normalized(static), ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8"
        )
        if not static.get("blocking_ok", static.get("ok", False)):
            record["status"] = "invalid_static"
            record["static_failure"] = static.get("blocking_issues", static.get("issues"))
            return 1
        module = f"strategy_library.generated.{installed.stem}"
        descriptor = load_strategy_descriptor(module)
        probe_frame = (
            pd.read_parquet(data_dir / "stock_daily.parquet")
            .sort_values(["stock_code", "trade_date"], kind="mergesort")
            .reset_index(drop=True)
        )
        single = probe_frame.loc[probe_frame["stock_code"] == protocol["inputs"]["symbols"][0]].reset_index(drop=True)
        behavioral = probe_strategy_behavior(
            descriptor, BehavioralProbeInputs(single_stock_frame=single, panel_frame=probe_frame)
        )
        (output / "behavioral_check.json").write_text(
            json.dumps(behavioral.to_dict(), ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8"
        )
        record["precheck_wall_sec"] = time.perf_counter() - check_start
        if not behavioral.ok:
            record["status"] = "invalid_behavior"
            return 1
        del probe_frame, single
        for imported_name in (
            "app.backtest_session_service",
            "config",
            "strategies.api",
            "tools.agent_strategy_backtest",
        ):
            if not Path(sys.modules[imported_name].__file__).resolve().is_relative_to(core.resolve()):
                raise ValueError("runtime imported outside the frozen core: " + imported_name)
        execution = protocol["execution"]
        extra = {
            "run.run_mode": "curve",
            "portfolio.engine": "broker",
            "portfolio.initial_capital": execution["initial_capital_cny"],
            "portfolio.position_size_method": execution["position_size_method"],
            "portfolio.max_positions": execution["max_positions"],
            "portfolio.max_single_position_pct": execution["max_position_fraction"],
            "portfolio.max_gross_exposure": execution["max_gross_exposure"],
            "portfolio.cash_buffer_pct": execution["cash_buffer_pct"],
            "portfolio.allow_partial_fill": execution["allow_partial_fill"],
            "portfolio.lot_size": execution["lot_size"],
            "portfolio.enable_group_diversify": False,
            "portfolio.empty_reentry_mode": "fill_all",
            "portfolio.force_close_mode": "mark_to_market",
            "run.signal_available_at": "after_close",
            "run.exec_buy_timing": "next_open",
            "run.exec_sell_timing": "next_open",
            "run.exec_shift_t1": True,
            "run.exec_allow_intraday": False,
            "run.exec_allow_after_hours_fixed_price_sell": False,
            "backtest.offset_days": execution["warmup_offset_days_config"],
            "backtest.exclude_st": False,
            "backtest.exclude_bj": True,
            "backtest.universe_prefixes": "300,301,688",
            "backtest.benchmark_code": "999999.SH",
            "backtest.benchmark_source_codes": "999999.SH",
            "backtest.benchmark_name": "Synthetic cash reference",
            "transaction_cost.enable": True,
            "transaction_cost.commission_rate": execution["commission_rate_each_side"],
            "transaction_cost.min_commission": execution["min_commission_cny"],
            "transaction_cost.stamp_duty_rate": execution["constant_sell_stamp_duty"],
            "transaction_cost.slippage_bps": execution["slippage_bps"],
            "transaction_cost.include_buy_commission": True,
            "transaction_cost.include_sell_commission": True,
            "trade_constraints.enable_volume_limit": False,
            "trade_constraints.enable_limit": True,
            "trade_constraints.enable_no_trade_day": True,
            "trade_constraints.require_next_bar": True,
            "performance.kernel_threads": 1,
            "performance.net_value_jit": True,
            "performance.state_machine_jit": True,
            "panel.incomplete_ohlcv_policy": "reject",
        }
        overrides = build_backtest_overrides(
            module=module,
            start_time=window["start"],
            end_time=window["end"],
            output_dir=output / "run",
            panel_source="parquet",
            panel_path=str(data_dir / "stock_daily.parquet"),
            profile_timing=True,
            extra_overrides=extra,
        )
        cfg = apply_config_overrides(get_config(reload=True), overrides)
        record["effective_task_settings"] = {
            "portfolio": {
                key: getattr(cfg.portfolio, key)
                for key in (
                    "initial_capital",
                    "position_size_method",
                    "max_positions",
                    "max_single_position_pct",
                    "max_gross_exposure",
                    "cash_buffer_pct",
                    "allow_partial_fill",
                    "lot_size",
                    "force_close_mode",
                )
            },
            "fees": {
                key: getattr(cfg.transaction_cost, key)
                for key in ("enable", "commission_rate", "min_commission", "stamp_duty_rate", "slippage_bps")
            },
            "tradability": {
                key: getattr(cfg.trade_constraints, key)
                for key in ("enable_limit", "enable_no_trade_day", "enable_volume_limit", "require_next_bar")
            },
        }
        request = SessionRequest.from_config(
            cfg, stock_code_list=tuple(protocol["inputs"]["symbols"]), descriptor=descriptor, artifact_policy="none"
        )
        session_start = time.perf_counter()
        outcome = run_backtest_session(request, raw_print=lambda *args, **kwargs: None, print_summary=False)
        record["session_wall_sec"] = time.perf_counter() - session_start
        result = outcome.result
        metrics = _metrics_from_result(result)
        objective = evaluate_objective(
            metrics=metrics,
            strategy_spec={"portfolio_num_j": 1, "portfolio_num_i": 2},
            min_return=execution["joint_target"]["cum_return_gte"],
            max_drawdown=execution["joint_target"]["max_drawdown_lte"],
            min_win_rate=execution["joint_target"]["actual_segment_win_rate_gte"],
        )
        record.update(
            {
                "status": "completed",
                "metrics": metrics,
                "objective": objective,
                "stage_timings_sec": dict(result.timings_sec),
                "resolved_config_hash": result.provenance.config_hash,
                "strategy_source_hash_from_runtime": result.identity.strategy_source_hash,
            }
        )
        ledger = result.payload.execution
        financial = {"equity_curve": normalized(result.payload.equity_curve)}
        for field in ("orders_df", "fills_df", "daily_state_df", "trade_segments_df", "trade_segments_summary_df"):
            value = getattr(ledger, field, None)
            financial[field] = normalized(value)
            if isinstance(value, pd.DataFrame):
                value.to_csv(output / f"{field}.csv", index=False)
        if result.payload.equity_curve is not None:
            result.payload.equity_curve.to_csv(output / "equity_curve.csv", index=False)
        financial["daily_position_snapshots"] = normalized(getattr(ledger, "daily_position_snapshots", ()))
        record["financial_digest"] = json_hash(financial)
        (output / "financial_payload.json").write_text(
            json.dumps(financial, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False),
            encoding="utf-8",
        )
        record["input_sha256_after_run"] = file_hash(data_dir / "stock_daily.parquet")
        record["source_sha256_after_run"] = file_hash(installed)
        if (
            record["input_sha256_after_run"] != record["input_sha256"]
            or record["source_sha256_after_run"] != record["candidate_source_sha256"]
        ):
            raise ValueError("source or input mutated during execution")
        return 0
    except Exception as error:
        record["status"] = "evaluation_failed"
        record["error"] = f"{type(error).__name__}: {error}"
        (output / "traceback.log").write_text(traceback.format_exc(), encoding="utf-8")
        return 1
    finally:
        record["evaluation_wall_sec"] = time.perf_counter() - evaluation_started
        record["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        (output / "measurement.json").write_text(
            json.dumps(normalized(record), ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        print(
            json.dumps(
                {
                    key: record.get(key)
                    for key in (
                        "candidate_id",
                        "window",
                        "input",
                        "status",
                        "evaluation_wall_sec",
                        "session_wall_sec",
                        "metrics",
                        "objective",
                        "error",
                    )
                },
                ensure_ascii=False,
            ),
            flush=True,
        )


if __name__ == "__main__":
    raise SystemExit(main())
