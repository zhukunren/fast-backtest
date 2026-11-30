"""
Integration-oriented config section loaders.
"""

from __future__ import annotations

import configparser
import os

from .loader_utils import pick_bool, pick_float, pick_int, pick_text
from .models import BacktestConfig, DiagnosticsConfig, TushareConfig


def build_tushare(parser: configparser.ConfigParser, *, backtest: BacktestConfig) -> TushareConfig:
    token_cfg = pick_text(parser, "tushare", "token")
    token_env = pick_text(parser, "tushare", "token_env", default="TUSHARE_TOKEN")
    token_env_alt = pick_text(parser, "tushare", "token_env_alt", default="TS_TOKEN")
    token = ""
    for env_name in (token_env, token_env_alt):
        env_token = str(os.environ.get(env_name) or "").strip()
        if env_token:
            token = env_token
            break
    token = token or token_cfg

    exchange = pick_text(parser, "tushare", "exchange", env="TUSHARE_EXCHANGE")
    cal_start = pick_text(parser, "tushare", "trade_cal_start", env="TRADE_CAL_START", default=backtest.start_time)
    cal_end = pick_text(parser, "tushare", "trade_cal_end", env="TRADE_CAL_END", default=backtest.end_time)

    return TushareConfig(token=token, exchange=exchange, trade_cal_start=cal_start, trade_cal_end=cal_end)


def build_diagnostics(parser: configparser.ConfigParser) -> DiagnosticsConfig:
    return DiagnosticsConfig(
        enabled=pick_bool(parser, "diagnostics", "enabled", env="DIAGNOSTICS_ENABLED", default=True),
        multi_start_enabled=pick_bool(
            parser, "diagnostics", "multi_start_enabled", env="DIAGNOSTICS_MULTI_START_ENABLED", default=False
        ),
        multi_start_step_days=pick_int(
            parser,
            "diagnostics",
            "multi_start_step_days",
            env="DIAGNOSTICS_MULTI_START_STEP_DAYS",
            default=20,
            minimum=1,
        ),
        multi_start_window_days=pick_int(
            parser,
            "diagnostics",
            "multi_start_window_days",
            env="DIAGNOSTICS_MULTI_START_WINDOW_DAYS",
            default=250,
            minimum=2,
        ),
        multi_start_max_starts=pick_int(
            parser,
            "diagnostics",
            "multi_start_max_starts",
            env="DIAGNOSTICS_MULTI_START_MAX_STARTS",
            default=8,
            minimum=1,
        ),
        robust_lambda=pick_float(parser, "diagnostics", "robust_lambda", env="DIAGNOSTICS_ROBUST_LAMBDA", default=0.5),
        robust_gamma=pick_float(parser, "diagnostics", "robust_gamma", env="DIAGNOSTICS_ROBUST_GAMMA", default=1.0),
        max_top1_profit_share=pick_float(
            parser,
            "diagnostics",
            "max_top1_profit_share",
            env="DIAGNOSTICS_MAX_TOP1_PROFIT_SHARE",
            default=1.0,
            minimum=0.0,
            maximum=1.0,
        ),
        max_trade_return_hhi=pick_float(
            parser,
            "diagnostics",
            "max_trade_return_hhi",
            env="DIAGNOSTICS_MAX_TRADE_RETURN_HHI",
            default=1.0,
            minimum=0.0,
        ),
        min_multi_start_robust_score=pick_float(
            parser,
            "diagnostics",
            "min_multi_start_robust_score",
            env="DIAGNOSTICS_MIN_MULTI_START_ROBUST_SCORE",
            default=-1e9,
        ),
    )


__all__ = ["build_diagnostics", "build_tushare"]
