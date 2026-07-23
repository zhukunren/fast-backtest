# Product Boundary

Status: active
Last verified: 2026-07-24

This branch is the maintained product line. Its supported surfaces are:

- V1 backtest engines, result contracts, data adapters, and release gates.
- Slot ownership and cash-execution lifecycle behavior.
- Versioned strategy source and configuration.
- Web catalog, detail, comparison, backtest, export, and cache-generation flows.
- The small public `jshs` package under `src/jshs`.

The product line does not include:

- Publication-oriented control planes, generated corpora, review bundles, or
  external-provider experiment orchestration.
- Web endpoints or UI for uploading and deleting strategies or updating market
  data. These mutations require a separate authenticated service and threat
  model before they can be reconsidered.
- Generated Web caches, logs, build output, or local credentials in Git.

## Change Rules

- Do not add strategy-specific exceptions to an engine or cache reader.
- A pending or partial sell continues to own its slot until shares reach zero.
- Missing held-stock quotes may carry the last close for valuation but cannot
  create a fill.
- Low-level cash execution without an explicit held-quote resolver remains
  fail-fast when a live position is displaced by another symbol.
- Cache generations are rebuilt from authoritative strategy source and config;
  old cache directories are never copied into a release branch.
- A new mutation surface must be isolated from the read/run Web service and
  must ship with authentication, authorization, audit, and recovery design.

## Required Checks

```powershell
git ls-files "paper/**" "tools/*paper*" "tests/*paper*" "tests_support/*paper*"
$forbidden = @("paper/" + "control_plane", "MANUSCRIPT" + "_Q", "q3_" + "official", "paper_" + "runtime", "natural_" + "corpus") -join "|"
rg $forbidden README.md docs tools tests tests_support app backtest core runtime_lifecycle trading web
python -m ruff check app backtest config core data integrations runtime_lifecycle src strategies strategy_library tests tests_support tools trading web
python -m mypy --config-file mypy-v1-contracts.ini
python tools/audit_maintainability.py
python tools/audit_complexity.py
python -m pytest tests web/tests
python tools/perf_smoke.py
python tools/hotpath_smoke.py
python web/tools/check_strategy_library_health.py --strict
cd web/frontend
npm ci
npm run build
```

The first two commands must produce no tracked-file or source-token matches.
Runtime cache health is evaluated after a fresh local cache rebuild and is not
represented by committed cache artifacts.

The full Pytest and `perf_smoke` gates require
`tests_support/fixtures/offline_smoke`. That fixture is not present in the
`8b292c6` Git tree, so a release remains blocked until the fixture has a
versioned or reproducible source. Do not substitute unrelated local data to
make those gates pass.
