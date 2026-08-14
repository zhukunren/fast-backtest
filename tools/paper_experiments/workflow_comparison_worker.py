from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from app.backtest_session_service import run_backtest_session_with_overrides
from config import get_config
from tools import agent_strategy_backtest

from .common import read_json, write_json


ROOT = Path(__file__).resolve().parents[2]


def _fixed_universe_runner(
    stock_codes: tuple[str, ...],
):
    def run_with_fixed_universe(
        base_cfg,
        overrides: Mapping[str, Any] | None = None,
        **kwargs: Any,
    ):
        if kwargs.get("stock_code_list") is not None:
            raise ValueError("paper worker received two stock_code_list values")
        return run_backtest_session_with_overrides(
            base_cfg,
            overrides,
            stock_code_list=stock_codes,
            **kwargs,
        )

    return run_with_fixed_universe


def run_candidate(
    *,
    protocol_path: Path,
    source_path: Path,
    output_dir: Path,
) -> dict[str, Any]:
    protocol = read_json(protocol_path)
    design = protocol.get("design")
    measurement = protocol.get("measurement_contract")
    if not isinstance(design, dict) or not isinstance(measurement, dict):
        raise ValueError("workflow protocol is missing design or measurement_contract")

    universe_spec = measurement.get("universe")
    data_spec = measurement.get("data")
    objective_spec = measurement.get("objectives")
    if not isinstance(universe_spec, dict) or not isinstance(data_spec, dict):
        raise ValueError("workflow protocol is missing universe or data settings")
    if not isinstance(objective_spec, dict):
        raise ValueError("workflow protocol is missing objectives")

    universe_path = (ROOT / str(universe_spec["path"])).resolve()
    expected_universe_artifact_hash = str(universe_spec["source_summary_sha256"])
    from .common import sha256_file

    if sha256_file(universe_path) != expected_universe_artifact_hash:
        raise ValueError("fixed universe artifact hash mismatch")
    universe_artifact = read_json(universe_path)
    nested_universe = universe_artifact.get("universe")
    universe = (
        nested_universe if isinstance(nested_universe, dict) else universe_artifact
    )
    raw_codes = universe.get("stock_code_list")
    if not isinstance(raw_codes, list):
        raise ValueError("fixed universe artifact has no stock_code_list")
    stock_codes = tuple(str(code).strip().upper() for code in raw_codes if str(code).strip())
    expected_count = int(universe_spec["count"])
    if len(stock_codes) != expected_count or len(set(stock_codes)) != expected_count:
        raise ValueError("fixed universe count or uniqueness mismatch")

    overrides = measurement.get("fixed_overrides")
    if not isinstance(overrides, dict):
        raise ValueError("workflow protocol has no fixed_overrides")
    start_time = str(measurement["start_time"])
    end_time = str(measurement["end_time"])
    panel_path = (ROOT / str(data_spec["panel_path"])).resolve()
    if sha256_file(panel_path) != str(data_spec["panel_sha256"]):
        raise ValueError("panel data hash mismatch")

    original_loader = agent_strategy_backtest._load_runtime_deps
    agent_strategy_backtest._load_runtime_deps = lambda: (
        get_config,
        _fixed_universe_runner(stock_codes),
    )
    try:
        payload = agent_strategy_backtest.run_agent_strategy_backtest(
            module_or_path=str(source_path.resolve()),
            start_time=start_time,
            end_time=end_time,
            output_dir=output_dir.resolve(),
            panel_source=str(data_spec["panel_source"]),
            panel_path=str(panel_path),
            profile_timing=True,
            allow_outside_generated=True,
            extra_overrides=overrides,
            min_return=float(objective_spec["cum_return"]["threshold"]),
            max_drawdown=float(objective_spec["max_drawdown"]["threshold"]),
            min_win_rate=float(
                objective_spec["actual_segment_win_rate"]["threshold"]
            ),
            min_slots=(
                int(measurement["portfolio"]["portfolio_num_j"]),
                int(measurement["portfolio"]["portfolio_num_i"]),
            ),
        )
    finally:
        agent_strategy_backtest._load_runtime_deps = original_loader

    universe_result = payload.get("universe")
    actual_hash = (
        str(universe_result.get("stock_code_hash", ""))
        if isinstance(universe_result, dict)
        else ""
    )
    actual_codes = (
        universe_result.get("stock_code_list", [])
        if isinstance(universe_result, dict)
        else []
    )
    expected_hash = str(universe_spec["stock_code_hash"])
    identity_ok = actual_hash == expected_hash and len(actual_codes) == expected_count
    payload["paper_protocol"] = {
        "experiment_id": str(protocol.get("experiment_id", "")),
        "fixed_universe_count": expected_count,
        "fixed_universe_hash": expected_hash,
        "universe_identity_ok": identity_ok,
    }
    if not identity_ok:
        payload["ok"] = False
        payload["status"] = "universe_identity_mismatch"
        payload["reason"] = (
            f"fixed universe mismatch: count={len(actual_codes)} hash={actual_hash}"
        )
        payload["failure_stage"] = "paper_protocol"
    write_json(output_dir / "summary.json", payload)
    return payload


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(list(argv) if argv is not None else None)
    try:
        payload = run_candidate(
            protocol_path=args.protocol.resolve(),
            source_path=args.source.resolve(),
            output_dir=args.output_dir.resolve(),
        )
        compact = {
            "ok": bool(payload.get("ok")),
            "status": str(payload.get("status", "")),
            "output_dir": str(args.output_dir.resolve()),
        }
        print(json.dumps(compact, ensure_ascii=True, sort_keys=True))
        return 0 if payload.get("ok") else 1
    except Exception as exc:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "ok": False,
            "status": "paper_worker_failed",
            "reason": str(exc),
            "error_type": type(exc).__name__,
            "failure_stage": "paper_worker",
        }
        write_json(args.output_dir / "summary.json", payload)
        print(json.dumps(payload, ensure_ascii=True, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
