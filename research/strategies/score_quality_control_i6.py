from research.common.strategy_proxy import export_strategy_symbols, load_strategy_proxy


_source = load_strategy_proxy(
    alias="score_quality_control_i6",
    source_path="research/probes/reversal_probe/score_quality_control.py",
)
globals().update(export_strategy_symbols(_source))


