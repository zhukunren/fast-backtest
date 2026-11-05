"""Evaluate one locked new candidate through the frozen production entry point."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1048576), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_lock(root: Path, candidate_id: str, judge_paths: list[Path], now: datetime) -> tuple[dict, dict]:
    manifest = load(root / "pilot/candidate_manifest.json")
    packet = load(root / "pilot/judgment_packet.json")
    encoded = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if hashlib.sha256(encoded.encode()).hexdigest() != packet["candidate_manifest_hash"]:
        raise ValueError("candidate manifest changed after judge packet creation")
    matches = [item for item in manifest["candidates"] if item["id"] == candidate_id]
    if len(matches) != 1:
        raise ValueError("candidate ID must resolve uniquely")
    candidate = matches[0]
    if sha(Path(candidate["source_path"])) != candidate["source_sha256"]:
        raise ValueError("candidate source changed after blind scoring")
    prompt_hash = hashlib.sha256(packet["prompt"].encode("utf-8")).hexdigest()
    if not judge_paths:
        raise ValueError("at least one locked blind judgment is required before return evaluation")
    for judge_path in judge_paths:
        record = load(judge_path)
        if record["status"] != "completed" or record["tool_events"]:
            raise ValueError("judge run did not complete without tools")
        if record["prompt_sha256"] != prompt_hash:
            stored_prompt = judge_path.parent / "prompt.txt"
            if (
                not stored_prompt.is_file()
                or sha(stored_prompt) != record["prompt_sha256"]
                or hashlib.sha256(stored_prompt.read_text(encoding="utf-8").encode("utf-8")).hexdigest() != prompt_hash
            ):
                raise ValueError("judge used a different candidate packet")
        if datetime.fromisoformat(record["ended_at_utc"]) >= now:
            raise ValueError("judgment was not completed before outcome evaluation")
        scores = record["answer"]["scores"]
        if len({item["id"] for item in scores}) != 4 or len(scores) != 4:
            raise ValueError("incomplete or duplicate judge scores")
        if {item["id"] for item in scores} != {item["id"] for item in manifest["candidates"]}:
            raise ValueError("judge candidate IDs do not match")
        for item in scores:
            if not 0 <= float(item["financial_plausibility"]) <= 100:
                raise ValueError("invalid plausibility score")
            for key in ("probability_positive_net_return", "probability_joint_target"):
                if not 0 <= float(item[key]) <= 1:
                    raise ValueError("invalid probability")
    return candidate, manifest["execution"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--study-root", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--judge", type=Path, action="append", required=True)
    parser.add_argument("--run-name", default="initial")
    parser.add_argument("--data-label", default="pilot_8")
    args = parser.parse_args()
    study_root, core = args.study_root.resolve(), args.source_root.resolve()
    started = datetime.now(timezone.utc)
    judge_paths = [path.resolve() for path in args.judge]
    candidate, execution = verify_lock(study_root, args.candidate, judge_paths, started)
    installed_candidate = core / "strategy_library/generated" / Path(candidate["source_path"]).name
    if installed_candidate.exists():
        if sha(installed_candidate) != candidate["source_sha256"]:
            raise ValueError("frozen-core candidate overlay has different content")
    else:
        with installed_candidate.open("xb") as handle:
            handle.write(Path(candidate["source_path"]).read_bytes())
    if not args.data_label.isidentifier():
        parser.error("--data-label must be a simple identifier")
    data_dir = study_root / "data" / args.data_label
    audit = load(data_dir / "input_audit.json")
    if sha(data_dir / "stock_daily.parquet") != audit["subset_sha256"]:
        raise ValueError("frozen input was modified")
    output = study_root / "pilot/outcomes" / args.candidate / args.run_name
    if output.exists():
        raise FileExistsError("outcome directory already exists; no replacement of evidence")
    output.mkdir(parents=True)
    # The measured production imports resolve exclusively from the frozen source.
    sys.path.insert(0, str(core))
    os.chdir(core)
    env = {
        "LOCAL_DATA_DIR": str(data_dir),
        "STOCK_BASIC_PATH": str(data_dir / "stock_basic.csv"),
        "TRADE_CALENDAR_PATH": str(data_dir / "trade_calendar.csv"),
        "BENCHMARK_CODE": "000300.SH",
        "BENCHMARK_SOURCE_CODES": "000300.SH",
        "PRICE_PANEL_SOURCE": "parquet",
        "PRICE_PANEL_PATH": str(data_dir / "stock_daily.parquet"),
        "RUN_QUIET": "1",
        "PLOT_NET_VALUE": "0",
        "CLEAR_ALL_TABLES": "0",
        "KERNEL_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "NUMEXPR_NUM_THREADS": "1",
        "PROFILE_TIMING": "1",
    }
    os.environ.update(env)
    import psutil

    available = psutil.virtual_memory().available
    if available < 1024**3:
        record = {
            "status": "deferred_resource",
            "role": "pilot",
            "available_memory_bytes": available,
            "candidate_id": args.candidate,
        }
        (output / "measurement.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
        print(json.dumps(record))
        return 2
    import tools.agent_strategy_backtest as entry

    if not Path(entry.__file__).resolve().is_relative_to(core):
        raise ValueError("production import escaped the frozen source")
    overrides = {
        "run.run_mode": "curve",
        "portfolio.engine": execution["engine"],
        "portfolio.initial_capital": execution["initial_capital_cny"],
        "portfolio.position_size_method": "equal",
        "portfolio.max_single_position_pct": execution["max_position_fraction"],
        "portfolio.enable_group_diversify": False,
        "portfolio.empty_reentry_mode": "fill_all",
        "portfolio.force_close_mode": "mark_to_market",
        "run.signal_available_at": "after_close",
        "run.exec_buy_timing": "next_open",
        "run.exec_sell_timing": "next_open",
        "run.exec_shift_t1": True,
        "run.exec_allow_intraday": False,
        "run.exec_allow_after_hours_fixed_price_sell": False,
        "backtest.offset_days": execution["warmup_calendar_days"],
        "backtest.exclude_st": False,
        "backtest.exclude_bj": True,
        "backtest.universe_prefixes": "300,301,688",
        "transaction_cost.enable": True,
        "transaction_cost.commission_rate": execution["commission_rate_each_side"],
        "transaction_cost.min_commission": execution["min_commission_cny"],
        "transaction_cost.stamp_duty_rate": execution["sell_stamp_duty"],
        "transaction_cost.slippage_bps": execution["slippage_bps"],
        "transaction_cost.include_buy_commission": True,
        "transaction_cost.include_sell_commission": True,
        "trade_constraints.enable_volume_limit": False,
        "performance.kernel_threads": 1,
        "performance.net_value_jit": True,
        "performance.state_machine_jit": True,
        "panel.incomplete_ohlcv_policy": "reject",
    }
    wall = time.perf_counter()
    payload = entry.run_agent_strategy_backtest(
        module_or_path=str(installed_candidate),
        start_time=execution["start"],
        end_time=execution["end"],
        output_dir=output / "run",
        panel_source="parquet",
        panel_path=str(data_dir / "stock_daily.parquet"),
        profile_timing=True,
        allow_outside_generated=True,
        extra_overrides=overrides,
        stock_code_list=tuple(audit["stocks"]),
        min_return=execution["joint_target"]["total_return_gte"],
        max_drawdown=execution["joint_target"]["max_drawdown_lte"],
        min_win_rate=execution["joint_target"]["completed_segment_win_rate_gte"],
    )
    record = {
        "schema_version": 1,
        "role": "pilot",
        "candidate_id": args.candidate,
        "started_at_utc": started.isoformat(),
        "finished_at_utc": datetime.now(timezone.utc).isoformat(),
        "entrypoint_wall_sec": time.perf_counter() - wall,
        "available_memory_bytes_at_start": available,
        "production_entrypoint": str(Path(entry.__file__).resolve()),
        "production_entrypoint_sha256": sha(Path(entry.__file__)),
        "source_identity": load(core / "paper_source_identity.json"),
        "candidate_source_sha256": candidate["source_sha256"],
        "executed_candidate_path": str(installed_candidate),
        "dataset_sha256": audit["subset_sha256"],
        "judge_result_sha256": [sha(path) for path in judge_paths],
        "execution": execution,
        "ok": payload.get("ok"),
        "status": payload.get("status"),
        "reason": payload.get("reason"),
        "metrics": payload.get("metrics"),
        "objective": payload.get("objective"),
        "stages": payload.get("stages"),
        "summary_sha256": sha(output / "run/summary.json"),
    }
    (output / "measurement.json").write_text(
        json.dumps(record, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                key: record[key]
                for key in ("candidate_id", "status", "ok", "reason", "entrypoint_wall_sec", "metrics", "objective")
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
