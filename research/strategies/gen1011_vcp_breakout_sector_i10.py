from __future__ import annotations

from copy import deepcopy

from research.strategies import gen1011_vcp_breakout_native_i10 as base
from strategies.generated._manual_support import run_template_strategy


STRATEGY_META = deepcopy(base.STRATEGY_META)
STRATEGY_META["require_board_member"] = True

build_time_ok = base.build_time_ok
build_board_time_ok = base.build_board_time_ok


def trade_function(df):
    return run_template_strategy(
        df,
        strategy_meta=STRATEGY_META,
        build_time_ok=build_time_ok,
        indicators_block=base._indicators,
        score_block=base._score,
        conditions_block=base._conditions,
    )

