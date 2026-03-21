from research.common.strategy_proxy import export_strategy_symbols, load_strategy_proxy


_source = load_strategy_proxy(
    alias="trend_strength_continuation_i6",
    source_module="strategies.qualified.gen_1006",
)
globals().update(export_strategy_symbols(_source))


