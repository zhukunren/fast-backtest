"""Standalone entrypoint for factor metric evaluation.

Examples:
    python projects/factor_research/main.py
    python -m projects.factor_research.main projects.factor_research.factors.builtin.price_volume_trend
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_FACTOR_REF = "projects.factor_research.factors.builtin.price_volume_trend"


def _load_factor_eval_deps():
    from config import get_config
    from projects.factor_research.factorlab import FactorEvaluationRequest, FactorResearchRunner
    from projects.factor_research.factorlab.tools.evaluate_factor import _parse_horizons

    return get_config, FactorEvaluationRequest, FactorResearchRunner, _parse_horizons


def build_parser(cfg) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="运行因子评估并计算 RankIC、ICIR、分组收益、覆盖率与质量门槛等指标。",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "factor_ref",
        nargs="?",
        default=DEFAULT_FACTOR_REF,
        help="因子模块 import path 或 .py 文件路径。",
    )
    parser.add_argument("--start", default=cfg.backtest.start_time, help="开始日期，格式 YYYYMMDD 或 YYYY-MM-DD。")
    parser.add_argument("--end", default=cfg.backtest.end_time, help="结束日期，格式 YYYYMMDD 或 YYYY-MM-DD。")
    parser.add_argument("--train-end", default="", help="训练集结束日期；留空则自动按样本 60%% 切分。")
    parser.add_argument("--validation-end", default="", help="验证集结束日期；留空则自动按样本 80%% 切分。")
    parser.add_argument("--horizons", default=",".join(str(item) for item in cfg.factors.horizons), help="收益 horizon 列表，逗号分隔。")
    parser.add_argument("--quantiles", type=int, default=cfg.factors.quantiles, help="分组数量。")
    parser.add_argument("--min-cross-section-size", type=int, default=cfg.factors.min_cross_section_size, help="最小截面样本数。")
    parser.add_argument("--max-stocks", type=int, default=cfg.factors.max_stocks_per_run, help="单次运行最多股票数；0 表示不限制。")
    parser.add_argument("--n-jobs", type=int, default=0, help="因子面板逐票计算并行数；0 表示使用 [joblib] n_jobs。")
    parser.add_argument("--preload-prices", action="store_true", help="先把本次股票池行情预加载到共享缓存，再并行计算因子。")
    parser.add_argument("--progress", action="store_true", help="显示行情预加载和逐票因子计算进度条。")
    parser.add_argument("--output-dir", default=cfg.factors.output_dir, help="因子评估输出目录。")
    parser.add_argument("--stock", action="append", default=[], help="仅评估指定股票代码；可重复传入。")
    parser.add_argument("--register", action="store_true", help="评估通过后追加写入因子注册表。")
    parser.add_argument("--neutralize-size", action="store_true", help="启用市值中性化。")
    parser.add_argument("--neutralize-industry", action="store_true", help="启用行业中性化。")
    parser.add_argument("--summary-only", action="store_true", help="只打印 summary，不打印 artifacts 明细。")
    return parser


def main(argv: list[str] | None = None) -> int:
    get_config, FactorEvaluationRequest, FactorResearchRunner, parse_horizons = _load_factor_eval_deps()
    cfg = get_config(reload=True)
    parser = build_parser(cfg)
    args = parser.parse_args(argv)

    request = FactorEvaluationRequest(
        factor_ref=args.factor_ref,
        start_time=args.start,
        end_time=args.end,
        horizons=parse_horizons(args.horizons),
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
        n_jobs=args.n_jobs,
        preload_prices=bool(args.preload_prices),
        progress=bool(args.progress),
    )
    result = FactorResearchRunner(cfg=cfg).evaluate(request)
    payload = result.summary if args.summary_only else result.to_dict()
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
