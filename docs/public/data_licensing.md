# Data and Licensing

The public `jshs` snapshot contains only small synthetic OHLCV fixtures for
examples and tests. They are generated for this project and are not a source of
real market data.

The full development workspace contains adapters, schemas, and may contain
locally generated research evidence or vendor-derived mappings. Those files are
not automatically redistributable. In particular, do not copy database dumps,
vendor CSV/Parquet files, cached panels, broker data, or provider responses into
the public snapshot without written permission from the data provider.

Before redistributing a new fixture or adapter, record:

- the data provider and the exact source or download endpoint;
- the applicable license or contract and whether redistribution is allowed;
- the time range, fields, transformations, and synthetic/anonymized status;
- attribution and any required notice text.

Users must obtain real-market data under their own valid agreement and remain
responsible for complying with provider terms, exchange rules, privacy law, and
local financial regulations. A backtest result is not investment advice or a
guarantee of future performance.
