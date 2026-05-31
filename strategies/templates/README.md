# Strategy Templates

This folder contains canonical templates used for AI or manual strategy creation.

## Templates
- `template.py`: TopN derived from portfolio 5x2 starter with clear `<editable>` blocks.
- `factor_driven_template.py`: factor-aware strategy template; approved factors enter through `projects.factor_research.factorlab.bridge` instead of being hardcoded inside the strategy.
- `v2_panel_strategy_template.py`: V2-native signal template; LLM should implement panel features and `build_v2_signals(panel)` here.
- `v2_rule_template.py`: V2 trading-rule template; LLM should edit only `RuleProfileSpec` rules here, such as `score_weighted_topn`, `pyramid_add`, `rebalance_to_target`, `risk_overlay_reduce`, `managed_exit_mode`, `trailing_stop_pct`, `cooldown_after_exit_days`, costs, settlement, and execution timing.
- `v2_rule_topn_equal_weight_template.py`: V2 acceptance-oriented rule template using fixed-slot TopN equal weight.
- `v2_rule_score_weighted_topn_template.py`: V2 acceptance-oriented rule template using score-weighted TopN sizing.
- `v2_rule_sequential_entry_template.py`: V2 acceptance-oriented rule template using sequential entry.
- `v2_rule_grid_rebalance_template.py`: V2 acceptance-oriented rule template using grid rebalance.
- `v2_rule_trailing_cooldown_template.py`: V2 acceptance-oriented rule template using `score_weighted_topn`, `trailing_stop_pct=0.10`, and `cooldown_after_exit_days=3`.
- `v2_rule_pyramid_add_template.py`: V2 acceptance-oriented rule template using `pyramid_add`, `pyramid_step_pct=0.05`, `pyramid_add_pct=0.25`, and `max_add_count=2`.
- `v2_rule_rebalance_to_target_template.py`: V2 acceptance-oriented rule template using `rebalance_to_target` with `rebalance_tolerance_pct=0.02`.
- `v2_rule_risk_overlay_reduce_template.py`: V2 acceptance-oriented rule template using `risk_overlay_reduce` with `risk_drawdown_pct=0.10` and `risk_reduce_pct=0.50`.
- Both V1 signal templates include optional full-market cross-sectional rank support through `use_market_rank` and `build_market_features(df)`.
- Strategies may also expose optional `build_panel_features(panel)` for the `stock_daily_all` panel fast path; it computes shared single-stock and cross-sectional columns before the engine splits the panel back into per-stock `trade_function(df)` inputs. Advanced strategies may expose `build_panel_signals(panel)` to return final `direction` rows directly and skip per-stock `trade_function()`.
- Imports shared helpers from `core/dataframe_utils.py`, `core/market_timing.py`, and `strategies/validation.py` (do not duplicate these).
- Runtime contract is class-only: the loader only accepts `class Strategy(BaseStrategy)`.
- Templates keep module-level editable blocks, then export `Strategy` via `strategies.factory.create_strategy_class(...)`.
- State machine runs in the backtest engine; strategies only emit RAW signals.
- JIT applies when `performance.state_machine_jit=1` (no shift warnings).
- Disable JIT via `STATE_MACHINE_JIT=0` or config to restore shift logging.

## How to Use
1. Copy the template to `strategies/builtin/` (tracked) or `strategies/generated/` (temporary).
2. Edit only the `<editable>` blocks plus `STRATEGY_META`.
3. For factor injection, either:
   - set `factor_specs=[("alias", "factor.module_or_path")]`, or
   - enable `use_registered_factors=1` and let the template load approved factors from `projects/factor_research/output/registry.jsonl`.
4. Point the runner to your module:
   ```powershell
   $env:STRATEGY_MODULE="strategies.builtin.my_strategy"
   python main.py
   ```

## Editable Blocks
- `indicators`: compute rolling indicators (no future data).
- `market_features`: compute the narrow feature column used for full-market daily ranking when `STRATEGY_META["use_market_rank"] = True`.
- `panel_features`: optional panel-wide feature hook. Sort by `["stock_code", "trade_date"]`, compute time-series features with `groupby("stock_code")`, compute cross-sectional features with `groupby("trade_date")`, and return a DataFrame that still contains `trade_date` and `stock_code`.
- `topn_features`: compute ranking columns used by `sort_spec` (required).
- `timing`: optional index timing filter.
- `conditions`: define `buy_cond` / `sell_cond`.
- `factor_attach` (factor-driven template): attach approved factors into the strategy dataframe.

## Rules
- Do not edit the signal generation block.
- Shift warnings are available only in non-JIT mode.
- Always sort by `trade_date` before any rolling or shift.
- TopN sorting appends `stock_code` as the final stable tie-breaker.
- `sort_spec` is required; its columns must exist in the returned df and be numeric.
- For full-market rank, set `use_market_rank=True`, keep `market_rank_feature_col` aligned with `build_market_features()`, and use `sort_spec=["+market_rank"]` or another configured rank column.
- For panel fast path, keep `trade_function(df)` single-stock compatible. It may read columns produced by `build_panel_features(panel)`, such as `ma5`, `ma10`, or `volume_rank_pct`, but should not require a full-market dataframe. Use `build_panel_signals(panel)` only when the strategy can produce final `direction`/`score` for all stocks at panel level.
- For V2-native strategy generation, keep signal logic in `v2_panel_strategy_template.py` and trading rules in `v2_rule_template.py`. Do not put `trade_function`, `STRATEGY_META`, or signal generation into a V2 rule module.
- V2 signal modules may define `STRATEGY_META`, `build_panel_features(panel)`, and `build_v2_signals(panel)` only; use `tools/v2_signal_acceptance_matrix.py` before real回测.
- Strategies must output `buy_signal_raw/sell_signal_raw`; the engine will derive final signals.
- `build_time_ok(stock_code)` should return an index df with `time_ok`, and `apply_timing_filter` aligns it to the stock df.
- Execution semantics: buy at next-day open, sell at signal-day close; next-day sell signals are shifted to avoid T+1 violations.
- If you handwrite a strategy without the template helper, you still must export `class Strategy(BaseStrategy)`.
