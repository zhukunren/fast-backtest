from research.common.strategy_proxy import export_strategy_symbols, load_strategy_proxy


_source = load_strategy_proxy(
    alias="quality_balance_reversal_i6",
    source_module="strategies.validated.gen_1004",
)
globals().update(export_strategy_symbols(_source))


