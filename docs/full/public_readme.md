# JSHS V1 Full Public Edition

JSHS V1 is a daily A-share backtesting workspace with a Python engine, CLI,
data adapters, strategy library, batch tools, Web strategy review service, and
Vue frontend. This public edition is a curated source release; it does not
contain real market data, vendor responses, credentials, private research
strategies, V2/V3 projects, or paper evidence.

## Quick start

```powershell
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install -r requirements.txt
Copy-Item config\config.example.ini config\config.local.ini
python tests\test_offline_smoke.py
```

For the Web UI:

```powershell
cd web\frontend
npm ci
npm run build
cd ..\..
python -m web
```

Open `http://127.0.0.1:5000`. Full setup, data onboarding, and deployment
security are documented in `docs/full/public_release.md`,
`docs/full/data_onboarding.md`, and `docs/full/web.md`.

## Data and credentials

Use your own licensed daily OHLCV data. Configure MySQL and TuShare through
environment variables such as `MYSQL_PASSWORD`, `TUSHARE_TOKEN`, and the
optional `TUSHARE_HTTP_URL` relay override. No real data or working token is
distributed with this release.

## Scope

This edition is an alpha research and engineering tool, not an investment
adviser or live-trading system. It supports daily backtests and Web review of
the deterministic `public_offline_smoke` demo; the CLI also includes the
`breakout_20` example. Minute bars, live trading, broker execution, real-market
fixtures, private strategy research, and V2/V3 projects are outside the public
release boundary.

## License

MIT. See `LICENSE` and `SECURITY.md`.
