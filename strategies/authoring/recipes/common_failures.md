# Common authoring failures

1. Future information: do not use negative shifts, negative `pct_change` periods, centered rolling windows, or t+1 prices in a t-day signal.
2. Unsorted history: sort by date before time-series operations; panel code must group by stock and restore the original key order.
3. Hand-written standard signals: return conditions to the fixed runtime or use public `finalize_signals()` in a panel hook.
4. Cross-sectional work in a single-stock frame: use market feature declarations or a panel hook.
5. Missing ranking output: every `sort_spec` column must exist, be numeric, and have an intentional missing-value policy.
6. Hot-path side effects: do not launch commands, read global configuration, write external files, or fetch remote data from strategy hooks.
