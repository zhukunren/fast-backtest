from research.common.strategy_proxy import export_strategy_symbols, load_strategy_proxy


_source = load_strategy_proxy(
    alias="score_trendbody_i6",
    source_path="strategies/_tmp_reversal_probe/score_trendbody.py",
)
globals().update(export_strategy_symbols(_source))


