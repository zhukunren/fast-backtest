"""CLI for the executable ESWA experiment protocol."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.eswa_experiments.protocol import ProtocolError, load_protocol
from tools.eswa_experiments.runner import build_execution_plan, run_experiment


def _output_path(raw: str) -> Path:
    output = Path(raw).expanduser().resolve()
    allowed = (ROOT / "output").resolve()
    try:
        output.relative_to(allowed)
    except ValueError as exc:
        raise ProtocolError(f"experiment output must be below {allowed}: {output}") from exc
    if output == allowed:
        raise ProtocolError("experiment output must be a dedicated directory below output/")
    return output


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run a frozen matched-budget ESWA experiment through the V1 backtest chain."
    )
    parser.add_argument("--protocol", required=True, help="Path to a resolved experiment protocol JSON.")
    parser.add_argument("--output-dir", required=True, help="Dedicated output directory below output/.")
    parser.add_argument(
        "--plan-only", action="store_true", help="Validate and write the execution plan without evaluating candidates."
    )
    parser.add_argument("--objective-limit", type=int, default=None, help="Limit objectives for pilot protocols only.")
    parser.add_argument(
        "--operator-command",
        default="",
        help="External JSON operator command used when a condition requests external_llm.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        protocol = load_protocol(args.protocol)
        output = _output_path(args.output_dir)
        if args.plan_only:
            if args.objective_limit is not None and protocol.role == "formal":
                raise ProtocolError("objective_limit is allowed only for pilot protocols")
            if args.objective_limit is not None and args.objective_limit < 1:
                raise ProtocolError("objective_limit must be positive")
            payload = {**build_execution_plan(protocol, objective_limit=args.objective_limit), "status": "planned"}
            if args.objective_limit is not None:
                payload["objectives_limited_to"] = min(args.objective_limit, len(protocol.payload["objectives"]))
            output.mkdir(parents=True, exist_ok=True)
            (output / "resolved_protocol.json").write_text(
                json.dumps(
                    {"protocol": protocol.to_dict(), "protocol_sha256": protocol.protocol_sha256},
                    ensure_ascii=True,
                    indent=2,
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )
            (output / "execution_plan.json").write_text(
                json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        else:
            payload = run_experiment(
                args.protocol,
                output,
                objective_limit=args.objective_limit,
                external_command=args.operator_command or None,
            )
    except (OSError, ProtocolError, ValueError) as exc:
        payload = {"status": "failed", "reason": str(exc)}
    print(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True, default=str))
    return 0 if payload.get("status") in {"planned", "completed"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
