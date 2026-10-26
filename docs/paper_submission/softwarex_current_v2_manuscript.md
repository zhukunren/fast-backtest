# JSHS: A Point-in-Time-Safe and Execution-Aware Research Software Framework for Reproducible Daily A-Share Backtesting

**SoftwareX manuscript draft V2**

> This draft is written for the current-version release plan. Quantitative results are intentionally marked `EVIDENCE
> REQUIRED` until the final clean release, frozen inputs, and publication benchmark have been completed.

**Authors:** [TO CONFIRM]

**Affiliations:** [TO CONFIRM]

**Corresponding author:** [TO CONFIRM]

## Abstract

Daily financial backtesting is often presented as a numerical calculation, although its conclusions depend on a chain of
software contracts: the historical availability of data, panel row identity, causal feature construction, portfolio
decision timing, order constraints, account state transitions, and the identity of the resulting artifacts. JSHS is an
open research-software framework for reproducible daily backtesting of Chinese A-share strategies. It combines an
immutable request and preparation boundary, point-in-time-aware panel contracts, panel-native strategy execution,
explicit account-phase scheduling, multiple declared execution engines, typed result projections, and immutable output
generations. A common session owner serves command-line, Web, and agent-assisted authoring workflows.

The evaluation is organized around software questions rather than investment performance. We test causal and
point-in-time invariants, financial-state transitions, cross-engine contracts, result publication, replay stability, and
resource use under a matched workload protocol. On the final release, the paper will report [EVIDENCE REQUIRED: number]
correctness fixtures, [EVIDENCE REQUIRED: number] mutation cases, exact parity results, normalized replay results, and
performance measurements for [EVIDENCE REQUIRED: workloads]. Public synthetic fixtures support token-free execution;
authorized market-data replay is bound to a documented panel identity and is not treated as openly redistributable.

JSHS is not presented as a profitability guarantee, a production broker simulator, a secure sandbox for arbitrary Python,
or evidence that an agent is superior to human researchers. Its contribution is a reusable and auditable research-
software architecture that makes important backtesting assumptions explicit and testable.

**Keywords:** research software; daily backtesting; point-in-time data; causal validation; portfolio execution; A-share
market; reproducibility

## 1. Motivation and significance

Backtesting software is commonly evaluated by whether it can produce a return curve from a strategy and a historical
price table. That interface is convenient, but it hides several assumptions that determine whether the curve has a
stable interpretation. A historical universe may be reconstructed from information that was not available at the time.
A rolling feature may be computed on rows that are not ordered by security and date. A signal may be evaluated after a
future bar is known. A portfolio may spend proceeds before they are settled, sell a position that was not yet held, or
use a closing price before the decision that makes the closing execution possible. Finally, a report may be overwritten
by a later run or lose the identity of the source and input that produced it.

These issues are software-engineering problems with financial consequences. They cannot be resolved by adding another
performance metric to a final equity curve. They require explicit ownership of data normalization, causal feature
construction, portfolio decisions, account execution, result projection, and artifact publication. A useful research
software system must also make its behavior available to several consumers: a command-line researcher, an interactive
strategy library, an automated authoring tool, and an independent reviewer working from a public release.

JSHS addresses this problem for daily Chinese A-share backtesting. The project is a V1 workspace containing a
panel-native execution path, an explicit strategy API, several portfolio engines, point-in-time data providers,
structured result artifacts, an offline smoke workflow, and a Web strategy library. The central design choice is to
represent the boundaries that influence a result as typed or machine-validated contracts. A backtest does not begin
with an unstructured DataFrame passed through a collection of convenience functions. It begins with an immutable
request, is prepared into a fixed execution plan and data identity, computes aligned decisions on a sealed panel, runs
an explicit account policy, and projects the result into validated artifacts.

This article makes four contributions as research software. First, it describes a unified execution boundary that
separates preparation, calculation, and publication while preserving the economic meaning of different account paths.
Second, it describes point-in-time and panel contracts that carry availability, row identity, ordering, and input
integrity into the execution identity. Third, it provides a reproducibility protocol covering public offline fixtures,
authorized market-data manifests, immutable result generations, and clean exported releases. Fourth, it evaluates the
implementation with causal, financial, lifecycle, replay, and matched-performance tests.

The article does not claim a new return predictor or a general solution to financial-market simulation. Codex-assisted
strategy authoring is supported because it is a practical consumer of the same contracts, but the paper does not infer
agent productivity, autonomy, or investment skill from an authoring example. The intended result is software that lets a
researcher state and inspect the assumptions of a daily backtest rather than silently inherit them from an execution
path.

## 2. Software description

### 2.1 Scope and operating model

JSHS targets daily-bar research for the Chinese A-share market. The primary workflow loads a versioned daily panel,
historical sidecars or point-in-time providers, a strategy module, and a configuration that fixes the date range,
universe, execution policy, costs, portfolio constraints, and result mode. The same session owner is used by the CLI,
Web strategy library, and authoring tools. This avoids a common reproducibility failure in which a user-facing path and a
benchmark path implement different financial semantics.

The public product boundary is the V1 workspace. V2 and V3 projects are maintained separately and are not hidden
dependencies of the software described here. Generated or private strategies are not part of the public release by
default. A public release contains the declared runtime, documentation, offline fixtures, tests, and release checks;
local databases, credentials, caches, and vendor-restricted market data are excluded.

### 2.2 Architecture and execution boundary

The main execution flow is:

```text
request/config
    -> session request and preparation
    -> immutable prepared backtest
    -> sealed PricePanel and RowSpace
    -> descriptor-owned strategy plan
    -> aligned decision batch or target-weight decision
    -> explicit account execution phases
    -> RunResult
    -> diagnostic/result projection
    -> validated immutable artifact generation
```

The preparation boundary resolves configuration overrides, strategy identity, execution policy, stock range, calendar,
panel identity, point-in-time inputs, and resource requirements. Once preparation completes, the resulting
`PreparedBacktest` is immutable from the computation path. The calculation entry point does not reload the strategy,
reinterpret configuration, acquire an output lock, or publish files. It creates only the account, temporal cache, and
execution state needed for that invocation. The application session owns staging, diagnostics, metadata, and final
generation publication.

This separation is important for both correctness and reuse. A failed calculation does not appear as a completed
financial generation. A failed publication does not replace an earlier valid generation. A pure calculation can be used
for a benchmark without accidentally writing artifacts that belong to another run. The publication protocol validates
payloads and manifests before activating a generation through an atomic pointer update.

### 2.3 Panel, point-in-time, and row-space contracts

The panel boundary owns security-code normalization, primary-key ordering and uniqueness, OHLCV validation, incomplete
row policy, and manifest verification. The resulting `PricePanel` is sealed before it enters the execution pipeline.
The `PanelIndex` stores stock/date offsets and next-row relationships explicitly. Strategies receive aligned read-only
views rather than being allowed to mutate the framework-owned price table.

When point-in-time inputs are enabled, the provider validates effective intervals, `available_at` visibility, duplicate
bitemporal keys, manifest hashes, and snapshot identity. Historical eligibility, names, industries, and corporate-action
inputs are aligned by the trading date on which they were available. Missing or future-visible records fail closed when
the selected contract requires them. The PIT identity is part of the panel, run, cache, and evaluation identity.

The row-space contract extends this identity to the actual row layout and data types. It records the stock/date
arrangement, eligibility and availability masks, trading calendar, and target mappings. This prevents two inputs with the
same sets of securities and dates but different missing-row positions from being treated as the same computational
input. Feature stores and node caches may reuse sealed internal arrays only when the full identity and ownership rules
match; external inputs and author outputs are copied at the boundary.

### 2.4 Strategy contract and causal computation

The normal rule/factor strategy implements a zero-argument `Strategy` with a declared metadata contract and panel-native
feature and signal methods. A strategy returns aligned `FeatureBatch` and `SignalBatch` objects. It produces raw boolean
intent and optional ranking columns; final selection, tradability checks, execution timing, and account state remain
framework-owned.

The authoring contract requires stable stock/date ordering before `rolling`, `shift`, or other time-series operations.
Stock-scoped features cannot access cross-sectional state. Cross-sectional features operate on the full panel and retain
the panel population used for ranking. Both paths are checked for key, row-order, OHLCV, and prefix-causality invariants.
An expert array profile is available for strategies that need direct NumPy operations, but it shares the same aligned
input and output contracts. A single-stock profile remains explicit and is not used as a hidden fallback for panel
execution.

### 2.5 Execution policies and account phases

JSHS exposes six engine presets: `legacy`, `slot`, `slot_broker`, `broker`, `fixed_rebalance`, and `target_weight`.
These names are not interchangeable performance labels. They describe different decision and execution contracts.
Signal-driven paths produce a `DecisionBatch` and use explicit selection and portfolio rules. Broker paths produce orders,
fills, risk events, and cash movements. Fixed rebalance consumes a declared target schedule. Target-weight strategies
compute absolute targets from an isolated account context after the close and execute them on the next official opening
phase under the declared T+1 rules.

The shared account scheduler represents settlement, opening sells, opening buys, closing actions, end-of-day valuation,
and the next close decision as explicit phases. It records blocked or partially completed orders instead of silently
converting them into a desired holding. Cash, inventory, available-to-sell quantity, price limits, suspension/volume
filters, lot sizes, costs, and end-of-window marking are owned by the relevant execution contracts. The resulting
account state is then projected into curve, assessment, order, fill, rejection, position, and daily-state artifacts.

This design allows the paper to distinguish a software invariant from a trading assumption. For example, the engine can
verify that a sell cannot use a position acquired on the same day under a T+1 policy. It cannot, by itself, establish
that an assumed after-hours fill is available in every real account; that assumption must remain visible in the protocol
and limitations.

### 2.6 Results and immutable artifact generations

The computation returns a schema-versioned `RunResult` with explicit payload types for curve, assessment, and single-stock
results. Decisions, orders, fills, risk events, daily account state, and position snapshots are structured fields rather
than optional DataFrame attributes or reflection-based accessors. Reporting functions project from the same result and do
not execute the account a second time.

The artifact writer stages a run in an isolated generation directory, writes required protocol and result files, validates
the payloads and manifest, writes a READY marker, and atomically publishes the generation pointer. Readers validate the
generation identity and payload hashes. A failed run or publication leaves no completed current generation. The
normalized replay protocol removes path, timestamp, run-identifier, and timing fields only where the protocol explicitly
declares them non-deterministic; financial data, decisions, and result content remain compared.

### 2.7 Web and agent-assisted authoring

The Web strategy library uses the same session owner and published artifact contract as the CLI. It does not contain a
second execution engine. Strategy source identity, catalog metadata, configuration, and generated artifacts are checked
against each other before publication. The Web service executes uploaded Python as trusted administrator code and is
therefore not a general security sandbox; deployment guidance requires loopback use or an explicitly isolated deployment.

The Codex authoring surface exposes capabilities, fields, scaffolding, checking, backtesting, and explicit validation
commands. A user can ask an agent to edit a strategy module and then inspect structured feedback from the real engine.
This is a reuse example for the contracts described above. The software contribution evaluated in this article is the
stable author-evaluate-result boundary, not a claim that a particular language model discovers profitable strategies.

## 3. Illustrative examples

### 3.1 Token-free offline smoke

The public release includes local price, stock-catalog, and trading-calendar fixtures. A fresh environment can run:

```powershell
python tests\test_offline_smoke.py
```

The smoke exercises the normal session path without a database or market-data token. It verifies that the fixture is
loaded through the same panel, strategy, execution, result, and artifact boundaries used by the full application. The
paper will report the final release-bound command, source hash, environment, result schema, and expected digest here.

**Result to insert:** `[EVIDENCE REQUIRED: final offline smoke command output and normalized digest]`.

### 3.2 Strategy authoring and structured backtest

A new strategy starts from the documented API and declares its execution shape, fields, feature scope, and ordering
requirements. The authoring tool can inspect fields and scaffold a profile, but the real backtest is the decisive
operation. The output includes a structured summary, objective checks where requested, source identity, input identity,
and artifact locations. Invalid source or data-contract results are kept distinct from valid but unmet research goals.

This workflow can be driven by a human or a repository-operating coding agent. The source module remains the only
authoritative candidate; chat text is not an untracked second implementation. A successful development run is still an
in-sample research observation and does not constitute an out-of-sample or live-trading result.

### 3.3 Target-weight account trace

The target-weight path illustrates why decision intent and actual execution must be separate. The strategy computes an
absolute target from the actual account after the close. The next official opening phase attempts sells and buys under
cash, lot, price, and T+1 constraints. The result exposes target weights, order intent, actual fills, rejected or
blocked quantities, end-of-day holdings, cash, and marked value. The assessment is built from actual fills and terminal
holdings rather than from the target request alone.

The final paper should include one compact fixture with a manually verified account trace, not a visually attractive
equity curve alone.

## 4. Quality assurance and verification

### 4.1 Verification layers

JSHS uses several verification layers because no single test type can establish a trustworthy backtest. Static checks
inspect source contracts, forbidden future-data forms, path boundaries, and dependency ownership. Unit and contract tests
check typed inputs and outputs. Financial fixtures verify account transitions and metrics against known outcomes. Prefix
causality tests perturb future rows or append future information and require historical decisions to remain unchanged.
Integration tests run the real session and artifact path. Release checks audit the exported public candidate rather than
assuming that the development checkout is publishable.

The current repository has dedicated tests for session lifecycle, data quality, engine registry, panel partitioning,
broker execution, target-weight orders, artifact generations, Web execution, strategy authoring, and dependency
boundaries. The final paper will report only the final release-bound counts and coverage values, because the current
worktree is still changing.

### 4.2 Causal and point-in-time checks

The causal test suite treats historical decisions as a function of the prefix of the available information. For a fixed
date and stock, changing later OHLCV rows must not alter an earlier feature, signal, selection, order, or account result.
Cross-sectional tests additionally ensure that the ranking population is not silently reduced by looking ahead to future
tradability. PIT tests apply the same principle to universe, name, industry, and corporate-action records: a record is
usable only after its declared availability time.

These tests do not prove that every possible user-authored Python expression is causal. They establish the enforcement
boundary for the supported strategy contract and fail closed when the framework cannot establish the declared input or
output invariants.

### 4.3 Financial-state and lifecycle checks

The execution tests compare more than a final return. They compare dates, holdings, cash, order quantities, fill prices,
costs, rejection reasons, risk events, daily marks, and transaction summaries. The shared account-phase tests cover
settlement, opening/closing order precedence, target freezing, available-to-sell state, and end-of-window valuation.
Artifact tests cover staging, manifest validation, READY publication, activation, current-pointer changes, failed
publication, and stale-generation rejection.

The final release will report a matrix of these checks rather than a single aggregate test count.

### 4.4 Current evidence and publication rule

The execution-core refactor record reports E06 stage evidence including financial exactness checks, 1,091 focused tests,
12 real Web backtests, and a fixed 200,000-row diagnostic. Those numbers are development evidence. They become paper
results only after the final E07-E08 source is clean, the inputs and commands are frozen, and the same measurements are
rerun against the release candidate.

**Final evidence to insert:**

- `[EVIDENCE REQUIRED: final source commit/tag]`;
- `[EVIDENCE REQUIRED: final Python and Web test counts]`;
- `[EVIDENCE REQUIRED: coverage and type-gate results]`;
- `[EVIDENCE REQUIRED: exact financial oracle matrix]`;
- `[EVIDENCE REQUIRED: causal/PIT mutation matrix]`;
- `[EVIDENCE REQUIRED: artifact replay digest]`.

## 5. Performance and reproducibility evaluation

### 5.1 Matched performance protocol

The performance study will compare the final implementation with a deliberately simple baseline under the same financial
inputs and output requirements. The baseline may use per-stock DataFrame operations and a straightforward execution
loop, but it must implement the same signal timing, universe, costs, tradability, and account semantics for the selected
fixture. An external library may be included only if its semantics are mapped explicitly; a different fill model is not a
fair speed comparison.

Each workload will identify the source commit, panel/PIT/sidecar identities, configuration, date window, stock range,
strategy, engine, result mode, output policy, Python and dependency versions, CPU/RAM, and thread settings. Preparation,
decision, execution, projection, total wall time, and peak process-tree RSS will be recorded separately. Repeated runs
will use fresh isolated output roots and a declared warm-up policy. Raw JSON will be retained and plots will be generated
from that JSON.

The paper will not convert a quick smoke measurement into a formal speedup claim. A speedup or non-regression statement
will be made only if the matched protocol and exact financial parity both pass.

### 5.2 Reproducibility protocol

The public release will support three distinct levels of reproduction:

1. **Offline software reproduction:** a fresh environment runs the public fixtures without vendor data or credentials.
2. **Authorized real-data replay:** a user obtains the documented panel through an allowed source, verifies its manifest
   and SHA-256, and runs the frozen protocol in a writable copy.
3. **Independent reproduction:** a separate party repeats the protocol in a separate environment and reports its own
   outcome. This cannot be claimed merely because the original authors replayed their own release.

The release will also distinguish deterministic software replay from adaptive agent generation. The first can be bound to
source and input identity. The second depends on model service revision, prompt context, hidden state, and conversation
history and therefore is not promised to regenerate byte-for-byte.

**Results to insert:** `[EVIDENCE REQUIRED: clean-install result, offline digest, authorized replay identity, and
independent-reproduction status]`.

## 6. Reuse, data, security, and limitations

### 6.1 Reuse

Researchers can use the standard strategy API for daily rule or factor experiments, select an execution engine whose
economic meaning matches the experiment, run curve or assessment modes, and retain schema-versioned artifacts. The
offline fixtures provide a starting point for tests and tutorials. The public release documentation explains how to
install dependencies, configure a local panel bundle, build the Web frontend, and audit a release candidate.

The framework is intentionally explicit about extension boundaries. A new strategy can add features and signals through
the public contract. It cannot replace the framework's finalization, account state machine, artifact publication, or
point-in-time checks by returning an arbitrary DataFrame. This reduces the amount of implicit behavior a reviewer must
reconstruct from a strategy example.

### 6.2 Market data and licensing

The public source does not redistribute vendor-restricted market data. The release will include synthetic or otherwise
redistributable fixtures sufficient for offline software verification. For authorized real-data studies, the data
document will record provider/acquisition procedure, schema, date span, row and security counts, price-adjustment
conventions, panel/PIT identities, and SHA-256 hashes. A user without lawful access to that exact panel can reproduce
the software contracts but cannot be promised the same financial result.

### 6.3 Security boundary

The Web service executes uploaded Python as trusted administrator code. It is not a sandbox, and the paper will state this
prominently. Local loopback use is the supported default. Any remote deployment requires authentication, transport
security, rate limiting, and process or container isolation appropriate for untrusted code. This boundary is part of the
software description, not an implementation detail to omit from the paper.

### 6.4 Limitations

The engine models declared daily-bar assumptions, not full market microstructure. Intraday order-book dynamics, queue
priority, partial-fill probability, market impact, account-specific financing, and every date-segmented tax rule are
outside the default contract. A backtest can therefore be internally correct under its declared execution assumptions
while still being an imperfect model of a live account.

The supported strategy contract also cannot prove causality for arbitrary Python programs that escape the declared data
and output boundaries. Unsupported inputs, malformed manifests, missing required availability information, and ambiguous
execution policies are rejected rather than silently approximated. Finally, performance depends on hardware, operating
system, dependency versions, data layout, and output policy; the paper will report environment-specific measurements,
not universal speed claims.

## 7. Conclusions

JSHS treats daily backtesting as a chain of research-software contracts rather than as a single calculation of returns.
Its current V1 design makes panel identity, point-in-time visibility, causal feature computation, portfolio decisions,
account phases, structured results, and artifact publication explicit enough to test and audit. The same boundaries serve
the CLI, Web strategy library, offline fixtures, and agent-assisted authoring workflow.

The paper's contribution is therefore an executable and reusable software architecture, evaluated with declared
correctness, reproducibility, and performance protocols. It does not claim investment profitability, model autonomy, or
complete market simulation. The final release and evidence capsule will determine the quantitative statements; until that
release is frozen, all numerical fields in this draft remain provisional.

## Data and code availability

`[TO COMPLETE AFTER RELEASE]` The final statement will provide the public repository, immutable version tag, archival DOI,
license, dependency instructions, offline fixtures, authorized-data manifest procedure, and support contact. The
statement will identify which results are reproducible without vendor data and which require lawful access to a frozen
panel.

## Declaration of generative-AI use

`[TO CONFIRM WITH AUTHORS]` If generative AI assisted with software, experiments, or writing, the final declaration will
name the tool and describe its role. The authors will review and approve the manuscript and remain responsible for the
accuracy, originality, licensing, and integrity of the submitted work.

## References

`[TO COMPLETE]` References should cover reproducible research software, point-in-time financial data, causal/backtesting
validation, daily portfolio execution, relevant A-share data constraints, and closely related backtesting systems. The
comparison section must distinguish software role and execution semantics rather than compare product names by raw
runtime alone.
