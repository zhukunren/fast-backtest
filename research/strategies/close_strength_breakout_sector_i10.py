from __future__ import annotations

from copy import deepcopy

from research.strategies import manual_close_strength_breakout_cfg_i6 as base
from strategies.generated._manual_support import build_board_time_ok, run_template_strategy


STRATEGY_META = deepcopy(base.STRATEGY_META)
STRATEGY_META["use_board_timing"] = True
STRATEGY_META["require_board_member"] = True
STRATEGY_META["portfolio_num_j"] = 5
STRATEGY_META["portfolio_num_i"] = 2

build_time_ok = base.build_time_ok


def trade_function(df):
    return run_template_strategy(
        df,
        strategy_meta=STRATEGY_META,
        build_time_ok=build_time_ok,
        indicators_block=base._indicators,
        score_block=base._score,
        conditions_block=base._conditions,
    )

