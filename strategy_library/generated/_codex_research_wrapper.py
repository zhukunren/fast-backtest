from __future__ import annotations

import importlib
import os

from strategies.factory import create_strategy_class


_BASE_MODULE = os.environ.get(
    "CODEX_RESEARCH_BASE_MODULE",
    "strategy_library.generated.codex_chase_dd_control_breakout",
)
_base = importlib.import_module(_BASE_MODULE)

STRATEGY_META = dict(_base.STRATEGY_META)
STRATEGY_META["portfolio_num_j"] = int(os.environ.get("CODEX_RESEARCH_PORT_J", STRATEGY_META.get("portfolio_num_j", 2)))
STRATEGY_META["portfolio_num_i"] = int(os.environ.get("CODEX_RESEARCH_PORT_I", STRATEGY_META.get("portfolio_num_i", 2)))

_base.STRATEGY_META = STRATEGY_META

trade_function = _base.trade_function
build_time_ok = _base.build_time_ok
build_board_time_ok = _base.build_board_time_ok

Strategy = create_strategy_class(
    trade_function=trade_function,
    strategy_meta=STRATEGY_META,
    build_time_ok=build_time_ok,
    build_board_time_ok=build_board_time_ok,
)
