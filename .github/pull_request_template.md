## Summary

Describe the user-visible change.

## Verification

- [ ] Relevant Python and Web tests
- [ ] `python tests\test_offline_smoke.py`
- [ ] `python tools\llm_authoring_gate.py` for strategy authoring/framework changes
- [ ] `python tools\perf_smoke.py` if code or architecture changed
- [ ] `python tools\hotpath_smoke.py` if a hot path, cache, state machine, NAV, scheduler, or panel path changed
- [ ] Full gate profile appropriate to the change

## Public Boundary

- [ ] The complete V1 workspace remains the only implementation surface
- [ ] Full-public exports contain no private data, credentials, generated research strategies, runtime output, or internal Git history
- [ ] Exporter, audit, and smoke were run from a clean candidate when the public boundary changed
- [ ] `CHANGELOG.md` updated for user-visible behavior changes
