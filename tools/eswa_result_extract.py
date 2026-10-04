"""Extract publication-ready summaries from an ESWA experiment output directory."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.eswa_experiments.analysis import extract_results


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract ESWA result tables from budget and trajectory artifacts.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--json-out", default="")
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        payload = extract_results(args.output_dir)
    except (OSError, ValueError) as exc:
        payload = {"status": "failed", "reason": str(exc)}
    rendered = json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True, default=str)
    print(rendered)
    if args.json_out:
        output = Path(args.json_out).expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered + "\n", encoding="utf-8")
    return 0 if payload.get("status") == "extracted" else 1


if __name__ == "__main__":
    raise SystemExit(main())
