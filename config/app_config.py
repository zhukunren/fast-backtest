"""
配置管理入口（Facade）:
- 配置值模型: config.models
- 基础解析工具: config.parsing
- 各 section 组装: config.sections
"""
from __future__ import annotations

import configparser
from pathlib import Path
from typing import Optional

from .models import (
    AIConfig,
    AppConfig,
    BacktestConfig,
    JoblibConfig,
    MysqlConfig,
    PathConfig,
    PerformanceConfig,
    PortfolioConfig,
    RunConfig,
    StrategyConfig,
    TradeConstraintConfig,
    TransactionCostConfig,
    TushareConfig,
)
from .sections import (
    build_ai,
    build_backtest,
    build_joblib,
    build_mysql,
    build_paths,
    build_performance,
    build_portfolio,
    build_run,
    build_strategy,
    build_trade_constraints,
    build_transaction_cost,
    build_tushare,
)

_CONFIG_CACHE: Optional[AppConfig] = None


def _build_parser(config_dir: Path, repo_root: Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(
        interpolation=None,
        inline_comment_prefixes=("#", ";"),
    )
    parser.read(
        [
            str(config_dir / "config.ini"),
            str(config_dir / "config.local.ini"),
            str(repo_root / "config.ini"),
            str(repo_root / "config.local.ini"),
        ],
        encoding="utf-8",
    )
    return parser


def load_config() -> AppConfig:
    config_dir = Path(__file__).resolve().parent
    repo_root = config_dir.parent
    parser = _build_parser(config_dir, repo_root)

    paths = build_paths(parser, repo_root=repo_root)
    backtest = build_backtest(parser)
    run = build_run(parser)
    joblib_cfg = build_joblib(parser)
    perf = build_performance(parser)
    strategy = build_strategy(parser)
    mysql = build_mysql(parser)
    tushare = build_tushare(parser, backtest=backtest)
    ai = build_ai(parser)
    transaction_cost = build_transaction_cost(parser)
    portfolio = build_portfolio(parser)
    trade_constraints = build_trade_constraints(parser)

    return AppConfig(
        paths=paths,
        backtest=backtest,
        run=run,
        joblib=joblib_cfg,
        performance=perf,
        strategy=strategy,
        mysql=mysql,
        tushare=tushare,
        ai=ai,
        transaction_cost=transaction_cost,
        portfolio=portfolio,
        trade_constraints=trade_constraints,
    )


def get_config(*, reload: bool = False) -> AppConfig:
    global _CONFIG_CACHE
    if reload or _CONFIG_CACHE is None:
        _CONFIG_CACHE = load_config()
    return _CONFIG_CACHE
