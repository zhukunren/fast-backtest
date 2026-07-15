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
python tools\full_quality_gate.py --profile full
```

If the full workspace includes the Web UI, build the frontend before publishing:

```powershell
cd web\frontend
npm ci
npm run build
```

For CI where runtime is limited:

```powershell
python tools\full_quality_gate.py --profile ci --skip-hotpath
```

This reduced command is diagnostic only. A release-candidate report must run
the hotpath gate against its checked-in canonical baseline; `--skip-hotpath`
cannot be used as D4/release evidence.

## Optional Real-Data Evidence

Run these only when the machine has the required local data or credentials:

```powershell
python tools\check_topn_slice.py --date 2025-05-16 --top 10
python tools\run_long_window_validation.py --case mysql_real --start-date 20240101 --end-date 20251231 --stock-limit 500
```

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
