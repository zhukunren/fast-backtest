"""Run the frozen Q3 black-box runtime oracle on one V1 strategy module."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests_support.paper_runtime_oracles import evaluate_strategy_path


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(str(temporary), str(target))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument("--prefix-rows", type=int, default=120)
    args = parser.parse_args(argv)
    report = evaluate_strategy_path(args.source, prefix_rows=int(args.prefix_rows))
    if args.json_out is not None:
        _write_json_atomic(args.json_out, report)
    print(json.dumps(report, ensure_ascii=True, sort_keys=True))
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
