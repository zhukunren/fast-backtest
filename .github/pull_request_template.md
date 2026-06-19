## Summary

Describe the user-visible change.

## Verification

- [ ] `python -m pytest tests\test_public_api.py tests\test_public_release_surface.py tests\test_documentation_contracts.py --cov=src\jshs --cov-report=term-missing --cov-fail-under=85 -q`
- [ ] `python -m ruff check src\jshs examples tests\test_public_api.py tests\test_public_release_surface.py tests\test_documentation_contracts.py`
- [ ] `python -m mypy src\jshs`
- [ ] `python examples\quickstart.py`
- [ ] `python tools\perf_smoke.py` if code or architecture changed

## Public Boundary

- [ ] Public docs/examples import from `jshs`
- [ ] No private data, credentials, generated artifacts, or internal output files added
- [ ] `CHANGELOG.md` updated for public behavior changes
