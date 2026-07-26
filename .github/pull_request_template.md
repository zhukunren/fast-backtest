## Summary

Describe the user-visible change.

## Verification

- [ ] `python -m pytest tests\test_public_api.py tests\test_public_benchmark_tool.py tests\test_public_contracts.py tests\test_public_release_surface.py tests\test_public_documentation_contracts.py --cov=src\jshs --cov-report=term-missing --cov-fail-under=85 -q`
- [ ] `python -m ruff check src\jshs examples tests\test_public_api.py tests\test_public_benchmark_tool.py tests\test_public_contracts.py tests\test_public_release_surface.py tests\test_public_documentation_contracts.py tools\audit_ci_constraints.py tools\audit_python_dependencies.py tools\audit_open_source.py tools\audit_public_hygiene.py tools\audit_sample_data.py tools\benchmark_public_api.py tools\check_release_version.py tools\check_release_artifacts.py tools\export_public_repo.py tools\smoke_installed_wheel.py tools\smoke_public_snapshot.py`
- [ ] `python -m mypy src\jshs`
- [ ] `python tools\audit_sample_data.py`
- [ ] `python tools\check_release_version.py`
- [ ] `python tools\benchmark_public_api.py --runs 10 --warmups 2 --repeat-factor 20 --json-out output\public_benchmark.json`
- [ ] `python tools\export_public_repo.py --target output\public_repo_check --clean`
- [ ] `python tools\smoke_public_snapshot.py --target output\public_repo_smoke`
- [ ] `python examples\quickstart.py`
- [ ] `python tools\perf_smoke.py` if code or architecture changed

## Public Boundary

- [ ] Public docs/examples import from `jshs`
- [ ] No private data, credentials, generated artifacts, or internal output files added
- [ ] `CHANGELOG.md` updated for public behavior changes
