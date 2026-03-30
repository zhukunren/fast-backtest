from research.common.strategy_proxy import export_strategy_symbols, load_strategy_proxy


_source = load_strategy_proxy(
    alias="reversal_loosemom_compact_plus_i10",
    source_path=r"D:\项目\急速回测_重构版\output\broad_template_search\20260316_201844\strategies\reversal_loosemom_t1_compact_plus.py",
)
globals().update(export_strategy_symbols(_source))


