# Contributing

This repository is still being split into a public package and an internal
application workspace. Keep public changes focused on `src/jshs/`, `examples/`,
packaging metadata, and public documentation unless the issue explicitly needs
internal engine work.

## Development Setup

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -e .[dev]
python -m ruff check src\jshs examples tests\test_public_api.py tests\test_public_benchmark_tool.py tests\test_public_contracts.py tests\test_public_release_surface.py tests\test_public_documentation_contracts.py tools\audit_ci_constraints.py tools\audit_python_dependencies.py tools\audit_open_source.py tools\audit_public_hygiene.py tools\audit_sample_data.py tools\benchmark_public_api.py tools\check_release_version.py tools\check_release_artifacts.py tools\export_public_repo.py tools\smoke_installed_wheel.py tools\smoke_public_snapshot.py
python -m mypy src\jshs
python -m pytest tests\test_public_api.py tests\test_public_benchmark_tool.py tests\test_public_contracts.py tests\test_public_release_surface.py tests\test_public_documentation_contracts.py --cov=src\jshs --cov-report=term-missing --cov-fail-under=85 -q
python tools\audit_public_hygiene.py
python tools\audit_sample_data.py
python tools\check_release_version.py
python tools\benchmark_public_api.py --runs 10 --warmups 2 --repeat-factor 20 --json-out output\public_benchmark.json
python tools\export_public_repo.py --target output\public_repo_check --clean
python tools\smoke_public_snapshot.py --target output\public_repo_smoke
python examples\quickstart.py
python -m build --outdir dist_public
python tools\check_release_artifacts.py dist_public
python tools\smoke_installed_wheel.py
```

Tag pushes matching `v*` and manual workflow dispatches run
`.github/workflows/release-artifacts.yml`, which builds audited release
artifacts and uploads them as workflow artifacts.

For internal engine changes, also run:

```powershell
python tests\test_offline_smoke.py
python tools\perf_smoke.py
```

Run `python tools\hotpath_smoke.py` when touching hot paths, panel data,
caches, state machines, batch scheduling, net value, or portfolio execution.

## Public API Rules

- README, examples, and public docs must import from `jshs`, not from internal
  roots such as `backtest`, `core`, `data`, `strategies`, or `strategy_library`.
- Quickstart examples must run offline with sample data.
- Public package lint and type checks must pass before adding new public APIs.
- Public package test coverage must stay at or above the CI threshold.
- Database, TuShare, Web, plotting, and notebook dependencies must stay in
  optional extras.
- Public candidate files must pass the hygiene audit for credentials, private
  paths, credential-bearing URLs, and oversized files.
- Public sample data must stay synthetic, small, sorted, complete, and aligned
  with `examples/sample_data/universe.csv`.
- `pyproject.toml`, `src/jshs/__init__.py`, `CHANGELOG.md`, and release tags
  must use the same public version.
- Built wheel and sdist artifacts must not include internal roots such as
  `backtest`, `strategies`, `tools`, `tests`, or `web`.
- Public repository snapshots must not include internal top-level directories.
- Public repository snapshots must install, lint, type-check, test, build, and
  run public examples independently.
- Public benchmark output must be reproducible from synthetic sample data and
  recorded as local evidence, not as a cross-framework performance claim.
- Generated strategies and private configs must not become public defaults.

## Pull Request Checklist

- Add or update tests for public behavior changes.
- Update `CHANGELOG.md` for user-visible public package changes.
- Keep sample data synthetic or clearly redistributable.
- Run the relevant verification commands and include them in the PR.
