from research.common.strategy_proxy import export_strategy_symbols, load_strategy_proxy


_source = load_strategy_proxy(
    alias="tighter_loosemom_j6_i1",
    source_path="research/_runs/broad_template_risk_current_20230101_20251231/strategies/reversal_tighter_loosemom_t1_compact_plus.py",
    portfolio_num_j=6,
    portfolio_num_i=1,
)
globals().update(export_strategy_symbols(_source))



