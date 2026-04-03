from research.common.strategy_proxy import export_strategy_symbols, load_strategy_proxy


_source = load_strategy_proxy(
    alias="volatility_confirmed_reversal_q_i6",
    source_module="strategies.validated.ai_volatility_confirmed_reversal",
)
globals().update(export_strategy_symbols(_source))


