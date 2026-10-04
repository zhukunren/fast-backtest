"""CLI for candidate freeze and one-time OOS evaluation."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.eswa_experiments.freeze import freeze_candidate, run_frozen_oos
from tools.eswa_experiments.protocol import ProtocolError


def _repo_path(raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else (ROOT / path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Freeze a formal ESWA candidate or claim its OOS evaluation once.")
    sub = parser.add_subparsers(dest="command", required=True)
    freeze = sub.add_parser("freeze")
    freeze.add_argument("--protocol", required=True)
    freeze.add_argument("--candidate", required=True)
    freeze.add_argument("--candidate-id", required=True)
    freeze.add_argument("--selection-rule", required=True)
    freeze.add_argument("--selection-evidence", default="")
    freeze.add_argument("--output", required=True)
    oos = sub.add_parser("oos")
    oos.add_argument("--protocol", required=True)
    oos.add_argument("--freeze", required=True)
    oos.add_argument("--output-dir", required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    try:
        if args.command == "freeze":
            payload = freeze_candidate(
                _repo_path(args.protocol),
                _repo_path(args.candidate),
                _repo_path(args.output),
                candidate_id=args.candidate_id,
                selection_rule=args.selection_rule,
                selection_evidence=args.selection_evidence,
            )
        else:
            payload = run_frozen_oos(_repo_path(args.protocol), _repo_path(args.freeze), _repo_path(args.output_dir))
    except (OSError, ProtocolError, ValueError) as exc:
        payload = {"status": "failed", "reason": str(exc)}
    print(json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True, default=str))
    return 0 if payload.get("status") in {"frozen", "completed", "invalid"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
