# Maintainability Debt Register

This register tracks large internal files that should not shape the public
`jshs` package surface.

The public repository contract excludes internal roots such as `projects`,
`web`, `backtest`, `strategy_library`, and `data`. That keeps current
maintainability debt from leaking into the public alpha package while internal
refactors continue.

## Current Priority

Use `python tools\audit_maintainability.py` for active V1 source budgets. For a
full workspace scan, inspect `git ls-files *.py` line counts before planning
large refactors.

Current highest-priority split candidates are:

- `web/library.py` - separate catalog loading, analysis helpers, and API
  projection code.
- `tests/test_batch_session_cache.py` - split cache setup, preload behavior,
  and regression cases.
- `web/tests/test_library_regressions.py` - split catalog, cache, and payload
  assertions.
- `backtest/netvalue/positions.py` - keep cost math and position projection in
  dedicated helpers.
- `projects/engine_v2/**` - keep isolated from the main project and split only
  inside the independent project boundary.

Do not mix these refactors with strategy deletion, generated-strategy churn,
release packaging changes, or performance changes. Each split should preserve
behavior first, then run the relevant focused tests plus the public snapshot
smoke if any public file is touched.
