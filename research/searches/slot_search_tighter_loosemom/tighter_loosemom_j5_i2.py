from research.common.search_strategy_sources import TIGHTER_LOOSEMOM_T1_COMPACT_PLUS
from research.common.strategy_proxy import export_strategy_symbols, load_strategy_proxy


_source = load_strategy_proxy(
    alias="tighter_loosemom_j5_i2",
    source_module=TIGHTER_LOOSEMOM_T1_COMPACT_PLUS,
    portfolio_num_j=5,
    portfolio_num_i=2,
)
globals().update(export_strategy_symbols(_source))



