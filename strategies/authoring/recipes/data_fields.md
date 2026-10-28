# Data fields and declarations

## Base daily fields

The normal daily strategy frame provides `trade_date`, `stock_code`, `open`, `high`, `low`, `close`, and `volume`. Treat types and missing values explicitly after the fixed runtime has normalized and sorted the frame.

Common optional source fields include `stock_name`, `amount`, `net_mf_amount`, `net_amount`, `net_amount_rate`, `pre_close`, and `pct_chg`. Availability depends on the configured data source. If a strategy needs an optional source column, declare it in `price_columns` so the runner loads it, and record it in `required_fields` for research auditability. Check its missing-value behavior before using it.

## Cross-sectional inputs and outputs

`cross_section_specs` is the only declaration entry. Source, grouping, numeric/categorical exposure and
weight columns must exist in the supplied inputs, feature outputs or predecessor operations. Each output
is a unique row-aligned derived column; keys, OHLCV, signals and internal framework columns stay protected.
A rank operation may declare `output_col`, `pct_col` and/or `count_col`.

Custom feature columns reach subsequent decisions directly. Reuse `CrossSectionSampleSpec` and
`cross_section_sample_mask` to make population, missing values, groups and denominators explicit. Fields
are not automatically supplied by declaring an operation. Column names do not imply a preferred indicator.

## Research contract

Before promotion or sealed validation, replace research-contract placeholders and record a falsifiable hypothesis, exact input dependencies, universe assumptions, expected regimes, and non-overlapping in-sample and out-of-sample periods. Draft backtests may run before this declaration is complete.
