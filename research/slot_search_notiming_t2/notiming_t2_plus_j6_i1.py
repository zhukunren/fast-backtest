from research.common.strategy_proxy import export_strategy_symbols, load_strategy_proxy


_source = load_strategy_proxy(
    alias="notiming_t2_plus_j6_i1",
    source_path="research/_runs/broad_template_finalists_current_20230101_20251231/strategies/reversal_notiming_t2_compact_plus.py",
    portfolio_num_j=6,
    portfolio_num_i=1,
)
globals().update(export_strategy_symbols(_source))



