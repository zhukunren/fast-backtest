from research.common.strategy_proxy import export_strategy_symbols, load_strategy_proxy


_source = load_strategy_proxy(
    alias="notiming_t2_hold6_j3_i2",
    source_path="research/_runs/broad_template_finalists_current_20230101_20251231/strategies/reversal_notiming_t2_compact_hold6.py",
    portfolio_num_j=3,
    portfolio_num_i=2,
)
globals().update(export_strategy_symbols(_source))



