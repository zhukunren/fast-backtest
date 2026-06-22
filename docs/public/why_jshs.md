# Why JSHS

`jshs` is deliberately small. The public alpha focuses on daily A-share
strategy prototypes that need deterministic offline examples before they need a
large research platform.

## Practical Difference

- The public API starts with `Backtest(strategy, data, broker).run()` instead of
  exposing the internal engine, Web UI, strategy library, or database adapters.
- Signals generated on day `t` execute at day `t+1` open, which keeps the basic
  alpha examples aligned with after-close signal timing.
- The data loader rejects duplicate rows, invalid dates, non-finite prices,
  non-positive OHLC prices, negative volume, and inconsistent OHLC rows before a
  backtest starts.
- The base install depends only on `numpy` and `pandas`; plotting, database, Web
  and development dependencies stay optional.
- Every public example runs on synthetic sample data, so a new user can verify
  the package without a vendor token, database, notebook server, or private
  config file.

## Current Proof Points

The public release gate runs lint, type checking, coverage, hygiene audits,
sample-data audits, snapshot export, package build, artifact checks, installed
wheel smoke, and all public examples.

The internal workspace also keeps performance smoke tests for the V1 engine, but
those are not yet a public benchmark claim. Treat them as engineering evidence,
not as a published comparison against other frameworks.

## When Not To Use It

Use a larger framework if you need minute bars, short selling, live trading,
portfolio optimization, an online research notebook, or a production broker
adapter today. Those are outside the current public alpha boundary.
