from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_validation_deps():
    from app.strategy_validation_service import StrategyValidationService
    from config import get_config

    return get_config, StrategyValidationService


def main() -> int:
    get_config, StrategyValidationService = _load_validation_deps()
    cfg = get_config(reload=True)
    parser = argparse.ArgumentParser(description="Run structured validation cases for a strategy module.")
    parser.add_argument(
        "--module",
        default=cfg.strategy.module,
        help="Strategy module import path. Defaults to config [strategy].module.",
    )
    parser.add_argument(
        "--protocol",
        default=str(ROOT / "docs" / "validation" / "strategy_validation_protocol_template.json"),
        help="Validation protocol JSON path.",
    )
    parser.add_argument(
        "--output-root",
        default="",
        help="Optional output root. Defaults to output/strategy_validation/<run_id>_<module>/",
    )
    args = parser.parse_args()

    service = StrategyValidationService()
    protocol = service.load_protocol(args.protocol)
    report = service.run(
        base_cfg=cfg,
        module=str(args.module).strip(),
        protocol=protocol,
        output_root=(Path(args.output_root) if str(args.output_root).strip() else None),
    )
    summary = report.get("summary") or {}
    print(f"module={report.get('module')}")
    print(f"protocol={report.get('protocol_version')}")
    print(f"decision={summary.get('decision')}")
    print(f"output_root={report.get('output_root')}")
    print(f"json_report={Path(report.get('output_root') or '') / 'validation_report.json'}")
    print(f"markdown_report={Path(report.get('output_root') or '') / 'validation_report.md'}")
    return 0 if bool(summary.get("passed")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
