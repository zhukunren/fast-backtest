# Maintainability Debt Register

Last verified: 2026-07-14

This register records the active-source maintainability baseline. The current
baseline has no cyclomatic-complexity or oversized-file exceptions.

## Current Priority

Use `python tools\audit_maintainability.py` for the 1200-line active-source
limit and `python tools\audit_complexity.py` for the cyclomatic-complexity limit
of 30. The size audit combines tracked and untracked Python files. Both budget
maps are empty; new threshold violations therefore fail without an exception.

Closed in the 2026-07-14 debt-clearance round:

- Eight functions above complexity 30 were split across broker lifecycle/risk-fill, one-stock projection, batch planning, net-value merge/cash execution, signal diagnostics, and declarative research-variant helpers.
- `backtest/netvalue/positions.py` moved cash execution to `cash_execution.py`; `data/market_data.py` moved frame/query helpers to `market_data_frames.py`.
- `web/exporter.py` now delegates execution and holding projections to `export_execution.py` and `export_holdings.py` with shared value helpers in `export_common.py`.
- `web/library.py` is now a compatibility facade over metadata, catalog, curve, runtime, and insight modules while retaining existing monkeypatch boundaries.
- `tools/updata_data.py` and `tools/updata_localdata.py` delegate low-frequency orchestration to state-aware runner modules; TuShare, MySQL, and `DRY_RUN` state remains synchronized.
- Agent, broker, batch-session, and Web-library regression suites were split by behavior. Shared batch worker builders live in `tests_support/batch_session_cache_support.py`.

## Verification Evidence

- maintainability audit: `oversize=0`, line limit `1200`.
- complexity audit: `hotspots=0`, threshold `30`.
- Ruff: all active-source roots passed.
- regression: V1 `1289 passed`, V2 `407 passed`, V3 `57 passed`.
- performance: comparison median `0.039s` versus `0.054s` baseline; all hotpath cases passed.

## Reopening Rules

Do not add a budget entry as a routine workaround. Any proposed exception must
name an owner, document a reduction plan and expiry, include focused regression
evidence, and demonstrate that a behavior-preserving split is not currently
practical. Lowering an exception below the hard threshold makes it stale and
fails the audit until removed.
