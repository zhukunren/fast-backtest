# Full Edition Web

The Web app is a strategy library UI for the V1 full workspace.

Start the backend:

```powershell
python -m web
```

Default URL:

```text
http://127.0.0.1:5000
```

For frontend development:

```powershell
cd web\frontend
npm ci
npm run dev
```

The Vite 8 and Vitest 4 toolchain supports Node
`^20.19.0 || ^22.12.0 || >=24.0.0`. The current workspace has also been
verified with Node `24.6.0`.

Use the Vite dev server through Flask:

```powershell
$env:WEB_VUE_DEV_SERVER = "http://127.0.0.1:5173"
python -m web
```

Run the frontend verification sequence before producing a release build:

```powershell
cd web\frontend
npm ci
npm run test:unit
npm run typecheck
npm run build
```

`test:unit` is non-interactive and includes V8 coverage. The stable source
whitelist enforces per-file statement coverage of at least `90%` and branch
coverage of at least `80%`; its current aggregate report is `98.62%` statements
and `92.74%` branches. The measured baseline for all executable frontend source
is only `40.22%` statements and `32.44%` branches. The overall `60%`/`50%`
threshold is therefore not enabled; the largest gaps are `App.vue`, the admin
pages, `DataTable`, and ECharts components.

From the repository root, `--include-web-build` makes the full quality gate run
the required frontend unit tests before the build and then audit the bundle:

```powershell
python tools\full_quality_gate.py --profile ci --include-web-build
```

At the current lockfile, `npm audit` reports no critical vulnerabilities.
Compatible fixes are not currently available for the Vite, PostCSS, or ECharts
advisories. Do not use `npm audit fix --force`; dependency updates must preserve
the supported Node/Vite/Vitest combination.

The Web app reads strategy entries from `web/strategy_library/<name>/` with:

- `strategy.py`
- `config.ini`

Runtime cache, logs, and generated result files are local artifacts. They must
not be committed.
