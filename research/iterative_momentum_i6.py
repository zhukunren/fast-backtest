from research.common.strategy_proxy import export_strategy_symbols, load_strategy_proxy


_source = load_strategy_proxy(
    alias="iterative_momentum_i6",
    source_module="strategies.qualified.ai_iterative_momentum",
)
globals().update(export_strategy_symbols(_source))


