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
- The 500-line debt ratchet is exactly 68 files / 53,253 lines.
- The complexity-15 debt ratchet is exactly 42 functions / 221 excess points /
  maximum complexity 29.
- The real offline `legacy + curve` runtime has a 117-module ceiling and a
  zero-exception denylist for optional broker, cash, slot-ledger, rebalance,
  single, and assess modules.

Growth fails the gate. Improvement also makes the old aggregate ceiling stale
and fails until the constants are lowered, so the baseline can only ratchet
down. The runtime import ceiling follows the same direction: new product code
must remain outside the default path unless that path actually owns the behavior.
The next reduction should prioritize `data/market_data.py`, data-update
orchestration, allocation, broker, and Web export modules; tests should be
split by behavior rather than by arbitrary line ranges.

## Active Structural Project

The V1 composable backtest-engine refactor is tracked in
`docs/architecture/COMPOSABLE_BACKTEST_ENGINE_REFACTOR_2026-07-14.md`.
The D0-D3 breaking cutover is implemented: no compatibility result objects,
dual runtime or permanent rollback flags remain. `CURRENT_ARCHITECTURE.md` is
the runtime source of truth. D4's formal protocol is frozen; the Web 14/14
rebuild and real old-release rollback drill passed. The five-engine 32-pair
Attempt 3 report is `status=failed` because the legacy, slot, and slot_broker
wall/decision confidence intervals are inconclusive. D4 remains in progress;
D5 has not started.

The post-Attempt-3 protocol now derives and hashes a local trade calendar from
the hashed panel, pins both releases to logical CPU index 2, and rejects runtime
system-CPU samples above mean 35% or p95 50%. Invalid environments retain their
directories and retry the whole pair up to ten attempts. The guarded
slot_broker 15-pair run is exploratory smoke only, not D4 completion evidence.

The code cutover addressed cross-module ownership, engine leakage, hidden data
contracts, and the dynamic process-reset registry. Remaining worker-global
performance caches are reset only at explicit worker/test lifecycle boundaries;
the normal session path neither registers callbacks nor invokes process reset.
D4 must keep hard-limit budgets at zero and must not increase either advisory
ratchet.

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
  distinct scopes; append-only logs/events stay outside the hash set. Web cache
  completed a 14/14 generation rebuild. The D4 harness also verifies that the
  old release neither reads nor writes schema-v2 and leaves the candidate
  generation hash unchanged during rollback.

- Eight functions above complexity 30 were split across broker lifecycle/risk-fill, one-stock projection, batch planning, net-value merge/cash execution, signal diagnostics, and declarative research-variant helpers.
- `backtest/netvalue/positions.py` moved cash execution to `cash_execution.py`; `data/market_data.py` moved frame/query helpers to `market_data_frames.py`.
- `data/market_data.py` moved Parquet L2 policy, window validation, cache I/O,
  and error classification into `data/market_data_l2.py`, reducing the facade
  to 946 lines while preserving its supported reader entry points.
- The hotpath gate now rejects missing, malformed, partial, parameter-mismatched,
  and invalid-measurement baselines; canonical baseline writes require an
  explicit full `--update-baseline` operation, and report output cannot alias
  the baseline without that authorization. Report validation and case-level
  comparison now live with the shared protocol helpers so the CLI remains
  below the 500-line debt threshold.
- `web/exporter.py` now delegates execution and holding projections to `export_execution.py` and `export_holdings.py` with shared value helpers in `export_common.py`.
- `web/library.py` is now a compatibility facade over metadata, catalog, curve, runtime, and insight modules while retaining existing monkeypatch boundaries.
- `tools/updata_data.py` delegates low-frequency orchestration to its state-aware runner; TuShare, MySQL, and `DRY_RUN` state remains synchronized.
- Agent, broker, batch-session, and Web-library regression suites were split by behavior. Shared batch worker builders live in `tests_support/batch_session_cache_support.py`.
- Duplicate Web metadata declarations, unused frontend design previews, the
  second long-form template copy, and ten one-off post-burst search scripts
  were removed. The Web holding/trade review was split into bounded helpers.
- Orphaned bulk-strategy generator/compactor scripts and deprecated OpenClaw
  walkthrough examples were removed. Web derived metrics and health status
  evaluation were split into bounded helpers, and a dead source-snapshot copier
  was deleted.
- Optional broker exports are lazy, and shared legacy net-value/orchestration
  modules import cash execution, slot-ledger projection, and fixed rebalance only
  inside the owning branch. A real offline-run import gate prevents those paths
  from leaking back into the default runtime.
- The superseded local-data updater pair, an orphaned benchmark sample, and a
  one-time index migration helper were removed; the configured updater remains
  the single raw-data ingestion entry point.

## Verification Evidence

Final counts, coverage, performance, and the worktree fingerprint are recorded
in the current structured full-gate report referenced by
`docs/architecture/PROJECT_9_SCORE_READINESS.md`. V2/V3 are outside this debt
score and are not used as compensating evidence for V1.

- V1/Web regression: the complete suite passes; the exact count is recorded in the structured gate report.
- statement/branch coverage: above the `75%` floor; the exact value is in the structured gate report.
- maintainability: hard oversize `0`; advisory `68` files / `53,253` lines.
- complexity: hard hotspots `0`; advisory `42` / excess `221` / max `29`.
- runtime imports: `legacy + curve` loads at most `117` local V1 modules and no
  denied optional-mode modules.
- performance: the focused seven-run comparison median was `0.038s` against the
  `0.054s` baseline; median process-tree peak RSS was `90.3 MiB` against the
  approximately `90.1 MiB` baseline with a 5% budget; all hotpath cases passed.
  Attempt 3 passed all five RSS and engine/result incremental gates, but the
  legacy, slot, and slot_broker wall/decision gates remain inconclusive.
- guarded exploratory slot_broker: 15 pairs; paired wall/decision medians
  `0.9740`/`0.9922`, CI upper bounds `0.9882`/`1.0055`, and CV
  `0.0178`/`0.0175`; five pairs retried, with at most three attempts observed.
  Its `smoke_only` status cannot close D4.
- frontend: largest manifest-referenced JavaScript chunk `307,105` bytes.

## Reopening Rules

Do not raise a hard or advisory budget as a routine workaround. Any proposed exception must
name an owner, document a reduction plan and expiry, include focused regression
evidence, and demonstrate that a behavior-preserving split is not currently
practical. Lower hard/advisory measurements make their old ceilings stale and
must be committed together with the reduced baseline.
