from research.common.strategy_proxy import export_strategy_symbols, load_strategy_proxy


_source = load_strategy_proxy(
    alias="bollinger_zscore_rebound_i6",
    source_module="strategies.validated.gen_1005",
)
globals().update(export_strategy_symbols(_source))


