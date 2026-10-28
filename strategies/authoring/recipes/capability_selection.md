# Capability selection

Select only the capabilities required by the hypothesis. The registry is the machine-readable source for hooks, metadata, dependencies, and prerequisites.

## Decision map

- Use `time_series_rules` for causal stock-local formulas.
- Use `cross_section` for declared rankings, aggregates, normalization or descriptive OLS/WLS exposure residuals.
  Declare `cross_section_specs`; all operations share one sample contract and one FeatureGraph date stage.
- Custom cross-stock formulas use `feature_scope="cross_section"` in the feature hook. Reuse the public
  `cross_section_sample_mask` and return aligned author-owned columns directly.
- Use `index_timing` to block new buys by an index history signal.
- Use `board_membership` to restrict candidates to explicit board constituents.
- Use `board_timing` to block new buys by explicit board-index signals. It does not imply membership.
- Use `nav_risk` or `drawdown_risk` for engine-owned new-position scaling. Keep exits in the signal rules.
- Use the `panel` profile only when whole-market vectorization or cross-stock computation materially helps. Normal panel scaffolds implement both `compute_features` and `compute_signals`. The `target_weight_decision` capability is the explicit exception: it produces a panel strategy with `compute_features` plus an allocation provider, and it removes signals, TopN and slot metadata.
- Use `target_weight_decision` only with `--portfolio-engine target_weight --run-mode curve` for an equity curve or `--run-mode assess` for actual-ledger assessment. Both modes use the same close-decision/next-open execution contract. Read `target_weight.md` before selecting it; unsupported risk overlays, timing, auxiliary/reference and position-policy combinations remain unavailable.

## Required wiring

Use only `cross_section_specs` for framework cross-sections. `CrossSectionSpec` validates method-specific
fields; ranks can expose rank, percentile and sample-count columns in one operation. Methods have a common
sample policy (`CrossSectionSampleSpec`), including eligible/panel population, optional boolean mask,
missing/finite handling and missing groups. Statistical variants are explicit, not selected by entry point.

Sources must be available from base inputs, the feature hook or declared predecessor operations. Output
names must be unique and cannot replace input or framework-owned columns. Industry, exposure and weight
data must actually exist. Parameters and data availability are distinct from capability availability.

The same kernels serve serial and parallel execution; the existing FeatureGraph partitions complete dates
and propagates eligibility. No legacy declaration is interpreted or converted at runtime. See
`strategies/templates/CAPABILITY_WIRING.md` for complete fields and neutral wiring shapes.

When board timing is enabled without membership, `board_index_codes` still cannot be empty. Membership and timing may share the same explicit board list but remain independent switches.

The timing runtimes load only their declared columns. Keep the scaffold defaults unless a timing formula needs another available source field; then update `index_timing_columns` or `board_timing_columns` together with the hook.

A declared `compute_signals()` hook is always the panel signal entry. A full price-panel source is
required; without it execution fails before signal generation.

Do not declare unsupported capabilities or absent inputs. A placeholder hook or missing required data is an authoring error.
