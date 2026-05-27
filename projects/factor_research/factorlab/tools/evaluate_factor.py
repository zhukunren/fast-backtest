"""用途:
- 调用因子研究运行器评估单个因子模块，输出分层收益与统计结果 JSON。
- 可选把结果登记到因子注册表，适合做单因子离线验证和研究留档。

用法:
- 评估模块：`python -m projects.factor_research.factorlab.tools.evaluate_factor projects.factor_research.factors.my_factor --start 20240101 --end 20251231`
- 限定股票并登记：`python -m projects.factor_research.factorlab.tools.evaluate_factor path/to/factor.py --stock 000001.SZ --register`
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_factor_eval_deps():
    from config import get_config
    from projects.factor_research.factorlab import FactorEvaluationRequest, FactorResearchRunner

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
    parser = argparse.ArgumentParser(
        description="评估单个因子模块在当前配置股票池上的表现，并输出结构化 JSON 结果。",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog=(
            "示例:\n"
            "  python -m projects.factor_research.factorlab.tools.evaluate_factor projects.factor_research.factors.builtin.price_volume_trend\n"
            "  python -m projects.factor_research.factorlab.tools.evaluate_factor path/to/factor.py --start 20240101 --end 20251231 --register"
        ),
    )
    parser.add_argument("factor_ref", help="因子模块路径，支持 Python import path 或文件路径。")
    parser.add_argument("--start", default=cfg.backtest.start_time, help="开始日期，格式 `YYYYMMDD`。")
    parser.add_argument("--end", default=cfg.backtest.end_time, help="结束日期，格式 `YYYYMMDD`。")
    parser.add_argument("--train-end", default="", help="可选：训练集结束日期。")
    parser.add_argument("--validation-end", default="", help="可选：验证集结束日期。")
    parser.add_argument("--horizons", default=",".join(str(item) for item in cfg.factors.horizons), help="收益 horizon 列表，逗号分隔。")
    parser.add_argument("--quantiles", type=int, default=cfg.factors.quantiles, help="分组数量。")
    parser.add_argument("--min-cross-section-size", type=int, default=cfg.factors.min_cross_section_size, help="最小截面样本数。")
    parser.add_argument("--max-stocks", type=int, default=cfg.factors.max_stocks_per_run, help="单次运行最多股票数。")
    parser.add_argument("--n-jobs", type=int, default=0, help="因子面板逐票计算并行数；0 表示使用 [joblib] n_jobs。")
    parser.add_argument("--preload-prices", action="store_true", help="先把本次股票池行情预加载到共享缓存，再并行计算因子。")
    parser.add_argument("--progress", action="store_true", help="显示行情预加载和逐票因子计算进度条。")
    parser.add_argument("--output-dir", default=cfg.factors.output_dir, help="结果输出目录。")
    parser.add_argument("--stock", action="append", default=[], help="仅评估指定股票代码；可重复传入。")
    parser.add_argument("--register", action="store_true", help="将结果追加写入因子注册表。")
    parser.add_argument("--neutralize-size", action="store_true", help="启用市值中性化。")
    parser.add_argument("--neutralize-industry", action="store_true", help="启用行业中性化。")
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
        n_jobs=args.n_jobs,
        preload_prices=bool(args.preload_prices),
        progress=bool(args.progress),
    )
    runner = FactorResearchRunner(cfg=cfg)
    result = runner.evaluate(request)
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
