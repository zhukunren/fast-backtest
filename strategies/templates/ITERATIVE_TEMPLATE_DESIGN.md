# Iterative Strategy Template

Status: default interface and end-to-end template-package comparison arm

`iterative_template.py` is the default interface reference for one Codex
strategy that is repeatedly modified and backtested until it satisfies the
user's objective. It does not delete or rewrite the existing scaffold and
reference templates; the long-form arm remains available solely for historical
A/B experiment continuity and whole-package comparison.

## Design Goals

1. The strategy produces signal intent; the framework owns trading semantics.
2. Codex can understand the strategy interface and discover the framework's
   public extension tools from one file.
3. Codex may freely create indicator functions, helpers, models, imports, and
   public API calls without editable-zone, indicator-count, condition-count,
   file-length, or complexity limits.
4. The active objective is external to the strategy source. Date range, data,
   universe, engine, costs, metric definitions, and target thresholds remain
   fixed during iteration.

## Interface

The strategy-logic contract is:

```python
def build_strategy_signals(
    df: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.DataFrame]:
    ...
    return buy_cond, sell_cond, out
```

The runtime passes a copied, normalized, chronological per-symbol frame. The
strategy may add columns but must preserve keys, rows, order, and source OHLCV.
Both conditions must align exactly with `out.index`.
`candidate_priority`, or another column declared by `sort_spec`, ranks same-day
buy candidates. It is not a position weight or an execution instruction.

The neutral implementation emits no signals and uses a constant priority. It
is an interface example, not an Alpha formula.

## Framework Ownership

The fixed runtime and engine own:

- raw-signal finalization and schema validation;
- next-bar execution semantics and A-share tradability rules;
- holdings, cash, allocation, fees, risk state, and NAV;
- TopN selection after strategy eligibility and priority are produced.

The strategy must not duplicate or replace these mechanisms to reach a target.
Causality, schema, signal ownership, and market-invariant failures invalidate a
run even if its performance numbers satisfy the target.

## Codex Freedom

There are no `<editable>` markers. Codex may rewrite the strategy workspace,
split logic into any number of functions or classes, import public repository
helpers, and add optional framework hooks. The runtime adapter is ordinary
Python; extend its wiring only when a public capability is needed.

Available extension paths are described rather than preloaded:

- market rank and breadth through metadata specs plus
  `build_market_features_hook`;
- index and board timing through their signal hooks;
- extra source fields through `required_fields` and `price_columns`;
- whole-market computation through public panel feature/signal hooks;
- engine-owned NAV and drawdown scaling through `risk_control` metadata.

Codex may inspect and call repository authoring tools while working. The
strategy module itself must not launch backtests, subprocesses, or credentialed
data pipelines during import or signal evaluation.

## Iteration Loop

```text
Maintain one strategy module. Keep the user's measurement conditions fixed.
Freely modify the strategy, run the framework backtest, read summary.json
first, and inspect other evidence only as needed. Fix invalid runs, continue
after valid but unmet runs, and stop immediately when every metric passes.
```

Candidate registries, source hashes, campaign state, mandatory change notes,
automatic rollback, promotion, and sealed validation are not part of this
default loop. They remain separate opt-in workflows.

## Manual Package Comparison

Use these independent authoring inputs:

- New arm: `strategies/templates/iterative_template.py`
- Optimized high-context arm: `strategies/templates/template_legacy_1268.py`
- Existing control: `strategies/templates/template.py`

The high-context arm keeps the historical filename for experiment continuity,
but is intentionally optimized to explain the current tools, constraints,
metadata switches, panel runtime switches, and fixed single-strategy loop. Its
recoverable historical baseline is `d840205:strategies/templates/template.py`
(`fe9eb189cb89a2889a956cc64a71bd2760ccb5f0` for the restored file); the active
arm is not required to remain byte-identical to that baseline.

These inputs do not form a context-length causal experiment. The iterative arm
starts from neutral Top1 behavior, while the high-context arm starts from an
active formula and Top10 metadata. Their comparison measures the end-to-end
effect of each complete template package. It cannot attribute an outcome to
context volume or progressive disclosure alone.

For a meaningful comparison, keep the model, user prompt, objective, date
window, data identity, universe, engine, costs, available tools, stop condition,
and iteration or time budget identical. Record target attainment, iterations,
elapsed time, invalid runs, best target gap, and final metrics. Do not require
either arm to use a particular search method. Freeze both input blobs at the
start of each trial; revisions between separate trial batches must be recorded
as a new experiment version.

For a context-only causal A/B, first give both arms identical executable code,
literal metadata, initial signals, and TopN behavior. Vary only the authoring
context, while keeping every runtime input and stopping rule above fixed. Build
that experiment from a shared neutral body instead of rewriting the historical
high-context asset.
