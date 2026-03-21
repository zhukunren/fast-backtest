from research.common.strategy_proxy import export_strategy_symbols, load_strategy_proxy


_source = load_strategy_proxy(
    alias="loosemom_reversal_t1_i6",
    source_module="strategies.builtin.codex_reversal_loosemom_t1_compact_plus",
)
globals().update(export_strategy_symbols(_source))


