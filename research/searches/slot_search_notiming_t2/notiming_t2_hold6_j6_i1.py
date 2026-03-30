from research.common.search_strategy_sources import NOTIMING_T2_COMPACT_HOLD6
from research.common.strategy_proxy import export_strategy_symbols, load_strategy_proxy


_source = load_strategy_proxy(
    alias="notiming_t2_hold6_j6_i1",
    source_module=NOTIMING_T2_COMPACT_HOLD6,
    portfolio_num_j=6,
    portfolio_num_i=1,
)
globals().update(export_strategy_symbols(_source))



