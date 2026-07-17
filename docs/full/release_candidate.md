# Full Edition Release Candidate

Use this checklist before publishing or handing off a full workspace candidate.

## Required Hygiene

```powershell
python tools\audit_full_release.py
```

The audit checks for committed secrets, private paths, oversized files, missing
full-edition docs, missing `config/config.example.ini`, and generated strategy
defaults.

## Required Gate

```powershell
python tools\full_quality_gate.py --profile full --include-web-build --json-out output\tools\v1_d4\final\full_quality_gate.json
```

`--include-web-build` runs the frontend type/build/bundle checks inside the
structured gate. It does not certify the fixed-path Web strategy cache or
close `D4-SCOPE-001`.

For CI where runtime is limited:

```powershell
python tools\full_quality_gate.py --profile ci --skip-hotpath
```

This reduced command is diagnostic only. A release-candidate report must run
the hotpath gate against its checked-in canonical baseline; `--skip-hotpath`
cannot be used as D4/release evidence.

## Real-Data Evidence

These checks are optional for an ordinary full-workspace handoff, but required
for a V1 D4 engine cutover. Run them only when the machine has the frozen local
data and credentials; absence is a release blocker, not a passing skip:

```powershell
python tools\check_topn_slice.py --date 2025-05-16 --top 10
python tools\run_long_window_validation.py --case mysql_real --start-date 20240101 --end-date 20251231 --stock-limit 500
```

The 2026-07-17 cutover evidence and external-harness identities are indexed in
`docs/architecture/V1_D4_D5_RELEASE_EVIDENCE_2026-07-17.md`.

## Do Not Include

- `output/`
- `dist/`
- `dist_public/`
- `build/`
- `data/panel_cache/`
- `web/data/`
- `web/user_workspaces/`
- Web strategy runtime caches or `run_meta`
- `config/config.local.ini`
- database dumps or vendor data
