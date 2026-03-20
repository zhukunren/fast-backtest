"""
配置管理入口（Facade）:
- 配置值模型: config.models
- 基础解析工具: config.parsing
- 各 section 组装: config.sections
"""
from __future__ import annotations

import configparser
from pathlib import Path
import threading
from typing import Optional

from core.exceptions import ConfigurationError

from .models import (
    AIConfig,
    AppConfig,
    BacktestConfig,
    DiagnosticsConfig,
    FactorsConfig,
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
    build_diagnostics,
    build_factors,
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
_CONFIG_LOCK = threading.RLock()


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
    try:
        config_dir = Path(__file__).resolve().parent
        repo_root = config_dir.parent
        parser = _build_parser(config_dir, repo_root)

        def _sec(name: str, fn, *args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except Exception as exc:
                raise ConfigurationError(f"load_config.{name} 解析失败: {exc}") from exc

        paths = _sec("paths", build_paths, parser, repo_root=repo_root)
        backtest = _sec("backtest", build_backtest, parser)
        run = _sec("run", build_run, parser)
        joblib_cfg = _sec("joblib", build_joblib, parser)
        perf = _sec("performance", build_performance, parser)
        strategy = _sec("strategy", build_strategy, parser)
        mysql = _sec("mysql", build_mysql, parser)
        tushare = _sec("tushare", build_tushare, parser, backtest=backtest)
        ai = _sec("ai", build_ai, parser)
        diagnostics = _sec("diagnostics", build_diagnostics, parser)
        factors = _sec("factors", build_factors, parser)
        transaction_cost = _sec("transaction_cost", build_transaction_cost, parser)
        portfolio = _sec("portfolio", build_portfolio, parser)
        trade_constraints = _sec("trade_constraints", build_trade_constraints, parser)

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
            diagnostics=diagnostics,
            factors=factors,
            transaction_cost=transaction_cost,
            portfolio=portfolio,
            trade_constraints=trade_constraints,
        )
    except ConfigurationError:
        raise
    except Exception as exc:
        raise ConfigurationError(f"load_config 失败: {exc}") from exc


def get_config(*, reload: bool = False) -> AppConfig:
    global _CONFIG_CACHE
    with _CONFIG_LOCK:
        if reload or _CONFIG_CACHE is None:
            _CONFIG_CACHE = load_config()
        return _CONFIG_CACHE
