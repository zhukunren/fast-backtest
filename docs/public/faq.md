# FAQ

## What is jshs?

`jshs` is an alpha Python package for lightweight daily A-share style
backtesting. The current public API focuses on offline examples, a simple
long-only runner, daily OHLCV data, and explicit strategy contracts.

## Is the alpha package production ready?

No. The package is usable for smoke tests, examples, and API feedback. It is
not yet a stable investment or production research platform.

## Does it require a database or vendor account?

No. The base install only depends on pandas and numpy. Public examples use
synthetic CSV sample data. Database, vendor, Web, and plotting dependencies
belong in optional extras.

## How are signals executed?

Signals are generated on day `t` and executed at day `t+1` open. This avoids
using a signal that is only known after close to buy at the same close.

## What columns does a strategy return?

Return the original rows plus:

- `buy_signal`
- `sell_signal`
- `score`

`score` ranks buy candidates when cash or position slots are limited.

## Can I use cross-sectional ranking?

Yes. The alpha examples include `examples/cross_sectional_rank.py`. Sort before
rolling or shifting, then rank within each `trade_date`.

## Can I use real market data?

Yes, if it fits the documented OHLCV schema. The public package does not ship
real market data and does not redistribute vendor data.

## Why are examples synthetic?

Synthetic data keeps the quickstart redistributable, deterministic, and fully
offline.

## Does the package include a Web UI?

No. The public alpha package is intentionally small. A Web UI should remain
separate unless it can be released without expanding the base install.

## What should I import?

Use imports from `jshs`, such as:

```python
from jshs import Backtest, Broker, Strategy
```

Internal application modules are not public API.
