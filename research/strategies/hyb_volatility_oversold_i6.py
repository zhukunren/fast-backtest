from research.common.strategy_proxy import export_strategy_symbols, load_strategy_proxy


_source = load_strategy_proxy(
    alias="hyb_volatility_oversold_i6",
    source_path="research/probes/reversal_probe/hyb_vol_os3.py",
)
globals().update(export_strategy_symbols(_source))


