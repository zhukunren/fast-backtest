# Maintainability Debt Register

Last verified: 2026-07-17

This register separates hard-limit violations from controlled debt. The current
baseline has no hard-limit exceptions, but it does retain explicitly measured
large-file, advisory-complexity, and bounded worker-process state.

## Current Priority

Use `python tools\audit_maintainability.py` and
`python tools\audit_complexity.py`. Both scans combine tracked and untracked
active Python files and enforce two levels:

- Hard limits remain zero-exception: no file above 1200 lines and no function
  above cyclomatic complexity 30.
- The 500-line debt ratchet is exactly 73 files / 57,118 lines.
- The complexity-15 debt ratchet is exactly 52 functions / 273 excess points /
  maximum complexity 29.

Growth fails the gate. Improvement also makes the old aggregate ceiling stale
and fails until the constants are lowered, so the baseline can only ratchet
down. The next reduction should prioritize `data/market_data.py`, data-update
orchestration, allocation, broker, and Web export modules; tests should be
split by behavior rather than by arbitrary line ranges.

## Completed Structural Project

The V1 composable backtest-engine refactor is tracked in
`docs/architecture/COMPOSABLE_BACKTEST_ENGINE_REFACTOR_2026-07-14.md`.
The D0-D5 local V1 backend cutover is implemented and evidenced: no
compatibility result objects, dual runtime or permanent rollback flags remain.
`CURRENT_ARCHITECTURE.md` is the runtime source of truth. The local V1 backend
D5 cutover is completed by the final clean gate, annotated tag, and
`local-main` fast-forward. Web cache/integration remains an explicit scope
exception, not a completed backend claim.

The code cutover addressed cross-module ownership, engine leakage, hidden data
contracts, and the dynamic process-reset registry. Remaining worker-global
performance caches are reset only at explicit worker/test lifecycle boundaries;
the normal session path neither registers callbacks nor invokes process reset.
Future changes must keep hard-limit budgets at zero and must not increase
either advisory ratchet.

The session path now uses ContextVar configuration and run-scoped context/cache
without a repository-wide session lock. Strategies that mutate module globals
still require caller-level serialization or process isolation.

Closed in the 2026-07-14/15 debt-clearance rounds:

- Public sparse-panel sells no longer remove a position without a fill; the
  regression fixes the corresponding equity collapse in `src/jshs`.
- Config-cache identity now includes all active env aliases, portfolio type
  failures remain errors, and MySQL credential fallback is explicit and
  fail-closed by default.
- Single-stock CSV writes are owned by `backtest.reporting`; run metadata no
  longer writes a manifest into an input directory unless explicitly enabled.
- Unused Runtime projection contexts were removed instead of being preserved by
  existence-only tests, and the strategy base contract now matches framework
  signal ownership.
- Tracked `dist`, `dist_public`, and `src/jshs.egg-info` outputs were removed;
  release tooling has one generated artifact root and rejects tracked rebuilds.
- The preload progress helper moved out of `data/market_data.py`, lowering the
  large-file debt ratchet without changing the hot data path.
- `app -> tools` was removed: reusable strategy static/security analysis now
  belongs to `strategies`, while `tools` retains compatibility CLI wrappers.
- Full V1 CI now collects all `tests` and `web/tests`, enforces 75% combined
  statement/branch coverage, and runs a strict typed-contract slice.
- Full-gate reports bind start/end Git and dirty worktree content, fail when
  repository identity changes during a run, and audit the pinned CI dependency
  closure transitively.
- ECharts was split into sub-500 KB production chunks guarded by a manifest
  bundle audit.
- V1 orchestration now uses explicit Decision, EngineRequest/EngineResult and
  discriminated schema-v2 RunResult contracts. The old runner/result modules,
  optional container accessors and ledger facts carried in DataFrame attrs were
  deleted across app, Web, tools, integrations and tests.
- The reset callback registry and its process-global module loader were removed;
  explicit reset targets are resolved lazily only when reset is requested.
- Engine ids now have one stable tuple; the catalog owns only the static id-to-preset
  mapping. Net-value and evaluation primitives receive explicit accounting and
  assessment policies instead of branching on engine names.
- `SegmentAssessmentSource` and `LedgerAssessmentSource` make assess inputs a
  required engine result contract, including broker risk fills.
- Backend artifacts now have a catalog plus release-isolated immutable
  generation staging, READY/current publication, integrity readers, and an
  explicit pointer activation tool. Direct and session generations expose
  distinct scopes; append-only logs/events stay outside the hash set. The full
  old-release backend rollback drill passed; Web fixed-path cache rebuilding is
  tracked separately by `D4-SCOPE-001`.

- Eight functions above complexity 30 were split across broker lifecycle/risk-fill, one-stock projection, batch planning, net-value merge/cash execution, signal diagnostics, and declarative research-variant helpers.
- `backtest/netvalue/positions.py` moved cash execution to `cash_execution.py`; `data/market_data.py` moved frame/query helpers to `market_data_frames.py`.
- `data/market_data.py` moved Parquet L2 policy, window validation, cache I/O,
  and error classification into `data/market_data_l2.py`, reducing the facade
  to 946 lines while preserving its supported reader entry points.
- The hotpath gate now rejects missing, malformed, partial, parameter-mismatched,
  and invalid-measurement baselines; canonical baseline writes require an
  explicit full `--update-baseline` operation.
- `web/exporter.py` now delegates execution and holding projections to `export_execution.py` and `export_holdings.py` with shared value helpers in `export_common.py`.
- `web/library.py` is now a compatibility facade over metadata, catalog, curve, runtime, and insight modules while retaining existing monkeypatch boundaries.
- `tools/updata_data.py` and `tools/updata_localdata.py` delegate low-frequency orchestration to state-aware runner modules; TuShare, MySQL, and `DRY_RUN` state remains synchronized.
- Agent, broker, batch-session, and Web-library regression suites were split by behavior. Shared batch worker builders live in `tests_support/batch_session_cache_support.py`.

## Verification Evidence

Final counts, coverage, performance, and the worktree fingerprint are recorded
in the current structured full-gate report referenced by
`docs/architecture/PROJECT_9_SCORE_READINESS.md`. V2/V3 are outside this debt
score and are not used as compensating evidence for V1.

- Current D5 candidate V1/Web regression: `1424 passed`; the frozen runtime
  candidate `0aa2cc8` preflight remains `1423 passed`.
- statement/branch coverage: `76.5%`, above the `75%` floor.
- maintainability: hard oversize `0`; advisory `73` files / `57,118` lines.
- complexity: hard hotspots `0`; advisory `52` / excess `273` / max `29`.
- performance: all hotpath cases pass. The formal five-engine matrix keeps the
  2% elapsed/decision and 5% process-tree RSS budgets unchanged; all engines
  pass effectively, with the original inconclusive `slot`/`broker` decision
  reports retained and supplied only by strict identical-input donors.
- frontend: largest manifest-referenced JavaScript chunk `307,105` bytes.

## Reopening Rules

Do not raise a hard or advisory budget as a routine workaround. Any proposed exception must
name an owner, document a reduction plan and expiry, include focused regression
evidence, and demonstrate that a behavior-preserving split is not currently
practical. Lower hard/advisory measurements make their old ceilings stale and
must be committed together with the reduced baseline.
