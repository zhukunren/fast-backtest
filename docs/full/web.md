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

Use the Vite dev server through Flask:

```powershell
$env:WEB_VUE_DEV_SERVER = "http://127.0.0.1:5173"
python -m web
```

Production build:

```powershell
cd web\frontend
npm ci
npm run build
```

The Web app reads strategy entries from `web/strategy_library/<name>/` with:

- `strategy.py`
- `config.ini`

Runtime cache, logs, and generated result files are local artifacts. They must
not be committed.
