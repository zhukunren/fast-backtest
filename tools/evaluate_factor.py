from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_factor_eval_deps():
    from config import get_config
    from factorlab import FactorEvaluationRequest, FactorResearchRunner

    return get_config, FactorEvaluationRequest, FactorResearchRunner


def _parse_horizons(raw: str) -> tuple[int, ...]:
    values: list[int] = []
    for token in str(raw or "").split(","):
        token = token.strip()
        if not token:
            continue
        value = int(token)
        if value > 0:
            values.append(value)
    return tuple(values)


def main() -> int:
    get_config, FactorEvaluationRequest, FactorResearchRunner = _load_factor_eval_deps()
    cfg = get_config(reload=True)
    parser = argparse.ArgumentParser(description="Evaluate a factor module on the configured universe.")
    parser.add_argument("factor_ref", help="Factor module path or Python import path")
    parser.add_argument("--start", default=cfg.backtest.start_time, help="Start date, e.g. 20240101")
    parser.add_argument("--end", default=cfg.backtest.end_time, help="End date, e.g. 20251231")
    parser.add_argument("--train-end", default="", help="Train split end date")
    parser.add_argument("--validation-end", default="", help="Validation split end date")
    parser.add_argument("--horizons", default=",".join(str(item) for item in cfg.factors.horizons))
    parser.add_argument("--quantiles", type=int, default=cfg.factors.quantiles)
    parser.add_argument("--min-cross-section-size", type=int, default=cfg.factors.min_cross_section_size)
    parser.add_argument("--max-stocks", type=int, default=cfg.factors.max_stocks_per_run)
    parser.add_argument("--output-dir", default=cfg.factors.output_dir)
    parser.add_argument("--stock", action="append", default=[], help="Limit to specific stock code; repeatable")
    parser.add_argument("--register", action="store_true", help="Append result into factor registry")
    parser.add_argument("--neutralize-size", action="store_true")
    parser.add_argument("--neutralize-industry", action="store_true")
    args = parser.parse_args()

    request = FactorEvaluationRequest(
        factor_ref=args.factor_ref,
        start_time=args.start,
        end_time=args.end,
        horizons=_parse_horizons(args.horizons),
        quantiles=args.quantiles,
        min_cross_section_size=args.min_cross_section_size,
        max_stocks=args.max_stocks,
        output_dir=args.output_dir,
        register=bool(args.register),
        neutralize_size=bool(args.neutralize_size),
        neutralize_industry=bool(args.neutralize_industry),
        train_end_time=args.train_end,
        validation_end_time=args.validation_end,
        limit_stock_codes=tuple(args.stock),
    )
    runner = FactorResearchRunner(cfg=cfg)
    result = runner.evaluate(request)
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
