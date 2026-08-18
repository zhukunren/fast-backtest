STRATEGY_META = {
    "portfolio_num_j": 2,
    "portfolio_num_i": 2,
    "use_index_timing": True,
    "use_board_timing": True,
}
STRATEGY_SEMANTICS = {
    "strategy_type": "mean_reversion",
    "holding_period": "short",
    "market": "A_share",
    "timeframe": "daily",
}
STRATEGY_DESCRIPTION = {
    "entry": "mean reversion entry",
    "exit": "mean reversion exit",
    "ranking": "rank by reclaim score",
}
STRATEGY_LIMITS = {
    "max_indicators": 30,
    "max_conditions": 10,
    "max_rolling_window": 250,
}
