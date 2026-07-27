from __future__ import annotations

from strategy_library.generated._codex_2021_now_acceptance_kernel import AcceptanceParams, make_strategy


PARAMS = AcceptanceParams(
    style="acceptance_quality_3x2",
    name="codex_2021_now_acceptance_quality_3x2",
    hypothesis=(
        "Selects only high-quality growth-board acceptance days: top cross-sectional impulse rank, high close "
        "location, contained upper shadow, and confirmed broad growth-board participation."
    ),
    market_pos_min=0.550,
    market_strong_min=0.045,
    ret1_min=0.088,
    ret1_max=0.175,
    ret3_min=0.135,
    ret5_min=0.180,
    ret5_max=0.520,
    close_pos_min=0.800,
    upper_shadow_max=0.220,
    accept_rank_max=10.0,
    take_profit_ret2=0.026,
    take_profit_ret3=0.058,
)


Strategy = make_strategy(PARAMS)
