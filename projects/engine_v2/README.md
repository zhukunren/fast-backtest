# Engine V2 Standalone Project

`projects/engine_v2/` is an intentionally independent subproject that hosts the future V2 backtest kernel.

Current status:
- Standalone packaging scaffold is in place
- Core request/result/domain contracts are in place
- Legacy `trade_function(df)` -> `SignalIntent` adapter is in place
- Minimal TopN + equal-weight portfolio policy is in place
- Execution-aware price proxy and cash-constrained sizing are in place
- Reserved cash metadata plus accounting-visible `blocked_cash` / `available_cash` / `pending_proceeds` / `buying_power` / `intraday_credit_headroom` / `margin_loan` / `margin_headroom` / `maintenance_margin_requirement` / `maintenance_margin_excess` snapshots are in place
- Minimal next-open execution policy is in place
- Structured rejection records are in place
- Partial fill support plus same-day multi-order cash chaining are in place
- Public `RunSpec.sell_cash_settlement_lag` settlement configuration is in place
- Shared per-bar liquidity queue plus sell position-limit partial fill semantics are in place
- Public `RunSpec.max_margin_loan` / `margin_interest_daily_rate` / `intraday_credit_limit` / `margin_buffer_ratio` controls are in place
- Basic margin-loan buying power, intraday credit, margin buffer, and daily financing accrual are in place
- Public `RunSpec.long_maintenance_margin_ratio` / `short_maintenance_margin_ratio` controls plus maintenance-margin gating and forced-liquidation workflow are in place
- Public `RunSpec.short_borrow_daily_rate` / `short_borrow_rate_tiers` plus tiered long-short borrow pricing are in place
- Short borrow availability plus cross-day locate-headroom / locate-recall semantics are in place
- Minimal long-only accounting engine is in place
- Minimal analytics/reporting pipeline is in place
- `run_backtest_v2()` can execute the standalone end-to-end path

Project layout:

```text
projects/engine_v2/
  pyproject.toml
  README.md
  docs/
  src/engine_v2/
  tests/
```

V2 docs:
- `projects/engine_v2/docs/README.md`
- `projects/engine_v2/docs/ENGINE_V2_STANDALONE_PROJECT_PLAN_2026-04-05.md`
- `projects/engine_v2/docs/ENGINE_V2_V1_BASELINE_DIFF_2026-04-05.md`
- `projects/engine_v2/docs/ENGINE_V2_REPLACEMENT_PLAN_2026-04-05.md`

Quick checks:

```powershell
python -m pytest projects/engine_v2/tests -q
python -m pytest projects/engine_v2/tests/test_v1_v2_baselines.py -q
```

Implemented so far:
- Contract-first public API (`RunSpec`, `ShortBorrowRateTier`, `EngineRequest`, `RunResult`)
- Standalone package/test layout under `projects/engine_v2/`
- `LegacySignalAdapter` that bridges current one-stock legacy strategies into V2 `SignalIntent`s
- `TopNEqualWeightPortfolioPolicy` that converts ranked long-only intents into minimal order requests
- `TopNEqualWeightPortfolioPolicy` now sizes against execution-aware price proxies, applies configured margin-buffered overnight headroom on day-zero sizing, and records portfolio-stage cash rejections plus `reserved_cash`
- `LongOnlyNextOpenExecutionPolicy` with volume/limit checks, fee/slippage/tax handling, structured execution rejections, pending-proceeds buying power, public settlement-lag support, shared per-bar liquidity queueing, basic margin-loan buying power, intraday credit, margin-buffer gating, maintenance-margin gating, later-date forced liquidation, daily financing accrual across later order dates, and cash/volume/position-limit partial fill support
- `LongOnlyAccountingPolicy` with FIFO lots, daily close valuation, frozen-cash release bookkeeping, pending-proceeds settlement tracking, intraday-credit netting, margin-loan repayment on settled proceeds, daily financing accrual, maintenance-margin requirement/excess snapshots, and `RunSpec`-driven cash release
- `LongShortNextOpenExecutionPolicy` / `LongShortAccountingPolicy` with blocked short-sale proceeds, `BUY_TO_COVER`, short-side market value, collateral release, maintenance-margin gating, margin-call `BUY_TO_COVER` / `SELL` liquidation, locate-recall closeouts, daily borrow-fee accrual, same-bar borrow-availability queueing via `short_borrow_available`, cross-day locate headroom via `short_locate_available`, and tiered borrow pricing via `short_borrow_rate_tiers`
- `DefaultAnalyticsPolicy` plus a working `run_backtest_v2()` pipeline with rejection diagnostics
- Reproducible V1/V2 baseline cases in `projects/engine_v2/tests/baseline_cases.py` (now 22 cases covering same-day sell-proceeds reuse, run-end pending proceeds, configurable settlement lag, shared-bar liquidity queueing, sell position-limit partial fill, margin-loan buying power, financing accrual, intraday credit, margin-buffered leverage, maintenance-margin-gated leverage, forced maintenance liquidation, minimal short borrow/collateral semantics, borrow-cap queueing, cross-day locate lifecycle headroom, locate-recall closeouts, and short borrow pricing tiers)
