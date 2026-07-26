# Changelog

All notable public package changes are tracked here.

The format follows Keep a Changelog, and this project uses semantic versioning
once it leaves alpha.

## [Unreleased]

## [0.1.0a1] - 2026-07-26

### Added

- Initial `src/jshs` public package alpha with `Strategy`, `Backtest`, `Broker`,
  `BacktestResult`, `load_prices`, and `python -m jshs.doctor`.
- Offline `quickstart`, custom strategy, and cross-sectional rank examples with
  synthetic sample OHLCV data.
- Alpha public docs for quickstart, strategy authoring, data contract, API
  reference, and limitations.
- Public FAQ and troubleshooting docs.
- Public package metadata, release manifest, and package boundary tests.
- Public hygiene audit for credentials, private paths, credential-bearing URLs,
  and oversized public candidate files.
- Ruff and mypy checks for the public package surface in CI.
- Public package coverage gate for the alpha API surface.
- Release artifact inspector for built wheel and sdist contents.
- Public repository snapshot exporter for checking open-source repository
  boundaries.
- Public snapshot smoke tool that verifies an exported public repository can
  install, lint, type-check, test, build, and run examples independently.
- Public-first root README with internal workspace guidance moved out of the
  package README.
- Synthetic sample universe file and sample-data release audit.
- Release artifact workflow for audited tag/manual build outputs.
- Installed-wheel smoke tool that validates `jshs-doctor` and public examples
  from a built wheel.
- Release checklist and version-consistency check for public package releases.
- Public contract tests for data validation, strategy outputs, broker edge
  cases, and result schemas.
- Fixed public repository contract documentation for publishing an exported
  snapshot instead of the internal workspace.
- Deterministic public API benchmark tool with JSON output and CI/snapshot smoke
  coverage.
- Maintainability debt register for large internal files that must stay outside
  the public package surface.
- Full-edition documentation, safe local config example, full release audit,
  full workspace quality gate, and full CI workflow for complete-feature
  handoff.

### Changed

- Replaced the full-workspace V1 portfolio runner with a static five-preset
  composition root and explicit Decision, EngineRequest, EngineResult, and
  schema-v2 RunResult contracts. The legacy runner/result facades and
  compatibility accessors were removed.
- Replaced domain `DataFrame.attrs` channels for orders, fills, risk fills,
  position snapshots, costs, precheck diagnostics, and direction overrides
  with typed result artifacts and explicit assessment sources.
- Replaced the process-global reset callback registry and import-time module
  registration with one lazy, explicit worker/test lifecycle reset surface.
- Open-source plan now treats the current package as an alpha skeleton rather
  than a release-ready public repository.
- Release documentation now makes local gates, artifact promotion, TestPyPI,
  and PyPI publishing explicit.
- Public data and strategy validation now reject ambiguous invalid inputs with
  `DataError` or `StrategyError`.
- Public package metadata and exported repositories now use a standalone package
  README, while wheel and sdist audits enforce explicit member allowlists.
- Release version checks now reject reuse of an existing `v<version>` tag when
  its peeled commit differs from the candidate `HEAD`.
- Full-gate evidence now uses portable schema v2 with Python executable
  fingerprints, portable temporary and TopN references, and recursive host-path
  rejection before a report can be promoted.

### Fixed

- Broker assessment and actual-trade projections now include explicit risk
  fills, and assess stock scopes no longer treat null values as a stock code.
- Performance smoke runs now isolate generated fixtures per invocation, and the
  full gate runs microbenchmarks before coverage-heavy suites without changing
  the baseline or regression tolerance.
- Public backtests retain a position when a pending sell cannot execute because
  the next daily bar is absent, instead of dropping the holding without a fill.
- Public strategies can reorder rows but cannot mutate input keys or OHLCV data;
  missing current bars are valued from the latest known close.
- Public broker configuration rejects non-numeric and non-finite values.

## [0.1.0a0] - 2026-06-19

### Added

- First public package alpha skeleton.
