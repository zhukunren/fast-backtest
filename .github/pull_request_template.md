## Summary

Describe the user-visible change.

## Verification

- [ ] `python -m pytest tests\test_public_api.py tests\test_public_release_surface.py -q`
- [ ] `python examples\quickstart.py`
- [ ] `python tools\perf_smoke.py` if code or architecture changed

## Public Boundary

- [ ] Public docs/examples import from `jshs`
- [ ] No private data, credentials, generated artifacts, or internal output files added
- [ ] `CHANGELOG.md` updated for public behavior changes
