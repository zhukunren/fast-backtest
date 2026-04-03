from research.common.strategy_proxy import export_strategy_symbols, load_strategy_proxy


_source = load_strategy_proxy(
    alias="exhaustion_rsi_reversal_i6",
    source_module="strategies.validated.ai_exhaustion_rsi_reversal",
)
globals().update(export_strategy_symbols(_source))


