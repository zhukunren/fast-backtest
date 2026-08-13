# JSHS: A Codex-Driven System for Auditable Rule-Strategy Search and Backtesting

**Authors:** [AUTHOR NAMES]

**Affiliations:** [AFFILIATIONS]

**Corresponding author:** [NAME, POSTAL ADDRESS, EMAIL]

## Abstract

Rule strategies that appear plausible or perform well on selected samples often fail joint historical constraints across a broad universe. When valid candidates are rare, development becomes iterative search, making backtest correctness and feedback latency practical constraints. JSHS is a Codex-driven strategy-development system built around a deterministic daily backtesting engine. A user states a historical contract; Codex edits one Python rule module, invokes stable commands, reads structured evidence, and repeats until the first contract-valid candidate meets all criteria. The engine enforces time direction, alignment, signal ownership, tradability, next-bar execution, costs, and portfolio accounting. It fits no predictor and claims no future profitability.

We evaluate this workflow under a pre-search protocol for 2021-2025 ChiNext and STAR Market stocks, targeting cumulative return >500%, maximum drawdown <30%, and completed-trade win rate >55%. No iteration or search-time budget was imposed. Of 22 valid candidates, 21 were `Unmet`; iteration 22 was the first `Passed` candidate, producing 506.0041% cumulative return, 7.4478% maximum drawdown, 65.1934% win rate, and 181 completed trade segments after declared costs. Three isolated replays produced the same normalized financial digest. A contract benchmark detected 108/108 modeled faults and accepted 54/54 controls. All 140 internal reference-versus-panel-native pairs matched exactly; wall-time ratios of 0.411-1.471 support only workload-specific claims. Real-command measurements covered 0.46-1.99 million target rows, with median wall times of 16.25-23.87 s and median peak RSS of 3.48-6.58 GiB. These results establish an auditable historical search-and-backtest workflow, not predictive validity.

**Keywords:** Codex; rule-based strategy; quantitative backtesting; strategy search; design by contract; reproducible research software

## Code metadata

| Item | Value | Evidence or location |
| --- | --- | --- |
| Current code version | 0.1.0a1 | `pyproject.toml` |
| Permanent repository link | [PUBLIC REPOSITORY URL] | To be completed before submission |
| Reproducible release | [RELEASE TAG AND DOI] | To be completed before submission |
| License | MIT | `LICENSE` |
| Languages and platforms | Python >=3.11; evaluated on Windows 11 | Frozen protocols and reports |
| Main workflow command | `python tools/codex_strategy.py backtest ...` | Canonical strategy command surface |
| Pre-search protocol SHA-256 | `b0d9adf9e43bd610afcb85c4fed7c58c0c26b59683ef50d103e116d5c0f3d2fe` | `protocol_longitudinal_search_20260812.json` |
| Frozen rule strategy SHA-256 | `c8458d33913e553cc54a1930a6606172cd443c5f294ae496d14342bb7ace62f3` | Generated first-passage module |
| Data-panel SHA-256 | `204857163855950700f53b8e84a4dbdd4edad7ad052ff6f21e0ce0bdbca9b83e` | Local Parquet measurement input |

## 1. Motivation and significance

Most backtesting software assumes that a researcher already has a strategy to evaluate. Established systems support event-driven, pipeline, vectorized, or AI-oriented research workflows [3-6]. In practice, a familiar economic story, clean code, or favorable performance on a local interval is insufficient to determine whether a rule set will satisfy return, drawdown, win-rate, causal, tradability, and cost constraints simultaneously across many securities. This does not imply that no strategy can pass; it means that passing candidates may be uncommon under a specified generation process and joint historical contract. Under that condition, development is better described as low-hit-rate search than as the implementation of one known-good idea.

Coding agents change the economics of this search. Official Codex documentation describes a repository workflow in which Codex can inspect files, make edits, and run local development tools [2], while systems such as RD-Agent illustrate broader agentic research workflows [8]. In this project, those general code capabilities are paired with strategy templates, financial-domain reasoning, and a dedicated backtest command. Codex can generate and revise rules much faster than a manual edit-run-inspect cycle. The bottleneck then moves toward the number of causally valid, consistently measured backtests that can be evaluated per unit time. The system is designed for that bottleneck.

The intended interaction is direct. A user can request, for example, “2021-2025, ChiNext and STAR Market, cumulative return >500%, maximum drawdown <30%, win rate >55%.” Codex converts the request into a frozen measurement contract, generates one initial rule strategy from a constrained template, invokes the backtester, reads the structured result, modifies the same source file, and repeats. A candidate is retained only when the run is valid and all strict inequalities pass. The resulting source, protocol, metrics, stages, and identities remain inspectable.

This positioning differs from a generic contract boundary for arbitrary external authors. JSHS does expose stable commands and reusable contracts, but its primary product goal is a Codex-centered strategy-development loop. It also differs from predictive modeling platforms: strategies are deterministic rules; the software fits no decision tree, boosting model, neural network, or return predictor. The target is historical constraint satisfaction. The software does not infer future returns and does not claim that a historical pass will remain profitable.

The contributions are:

- an operational loop from a natural-language historical objective to repeated Codex-authored rule strategies and structured backtest evidence;
- a dedicated panel-native engine with explicit causal, alignment, ownership, tradability, transaction-cost, and portfolio contracts;
- an `Invalid`/`Unmet`/`Passed` state model that separates implementation validity from financial target attainment;
- a complete first-passage search trace, exact replay check, contract fault benchmark, internal equivalence benchmark, and real-command scaling measurements; and
- a deliberately narrow claim boundary that excludes future prediction, out-of-sample profitability, general search success rates, model superiority, and cross-framework speed superiority.

## 2. Software description

### 2.1 Codex control loop

Figure 1 shows the system. Codex is the authoring and decision agent. The user fixes the historical objective; Codex inspects templates and framework capabilities when needed, edits a single generated strategy module, runs the backtest command, and reads the returned evidence. The backtesting engine does not choose the next strategy. It evaluates exactly the submitted source under the frozen contract.

![Figure 1. JSHS architecture. The user supplies a historical objective, Codex edits one pure-rule strategy, the canonical command enforces contracts and executes the panel-native backtest, and structured evidence drives the next iteration or the first-passage stop.](figures/figure_1_architecture.png)

The canonical command surface contains six verbs: `capabilities`, `fields`, `scaffold`, `check`, `backtest`, and `validate`. Normal strategy production centers on `backtest`; discovery commands are used only when optional market, timing, board, field, or panel capabilities are needed. `validate` is reserved for explicit promotion or sealed-validation tasks rather than being silently inserted into every research iteration.

The recommended state transition is:

1. Freeze dates, universe, execution, costs, portfolio construction, and strict objectives.
2. Generate or revise one deterministic rule-strategy source file.
3. Run the protected backtest worker and inspect `summary.json` first.
4. Classify the run as `Invalid` if causal or structural invariants fail, `Unmet` if it is valid but misses any objective, or `Passed` if every strict objective passes.
5. For `Invalid`, fix the source without interpreting financial metrics; for `Unmet`, use the valid evidence to revise the same source; for `Passed`, stop source modification and preserve the complete trace.

The protocol may contain an infrastructure timeout to isolate a failed worker. It is not a search-time budget and does not turn a rare-candidate search into a fixed-duration competition.

### 2.2 Pure rule-strategy interface

A strategy subclasses `BaseStrategy` and declares its contract metadata. It computes features from a read-only `PanelView`, then returns aligned `FeatureBatch` and `SignalBatch` objects. Candidate ranking and Boolean entry/exit decisions are explicit expressions over lagged OHLCV, cross-sectional ranks, and market aggregates. The frozen first-passage strategy uses multi-horizon momentum, volatility, breakout, breadth, close-location, and causal exit rules. It contains no training stage, label construction, fitted parameters, probabilistic scorer, or serialized model artifact.

This distinction matters for interpretation. Codex may use financial knowledge to propose momentum, breakout, reversal, breadth, or risk-control hypotheses and to inspect failure patterns. That knowledge can improve the plausibility and diversity of candidate generation. The present study does not isolate its causal contribution, however; the only measured evidence is the observed sequence of submitted rule sources and backtest results.

### 2.3 Panel-native execution and contracts

The engine normalizes the market panel once into `PricePanel`, whose index fixes security offsets, trading-date order, and same-security chronology. `PanelView` exposes aligned read-only arrays. Strategy-created columns enter `FeatureBatch`; entry and exit ownership enter `SignalBatch`; cross-sectional selection yields `SelectionBatch`; `QuoteStore` reuses the same index during portfolio execution. This avoids repeated per-security DataFrame reconstruction and makes row identity explicit.

Contract checks apply design-by-contract principles [1] at several layers. Static diagnostics reject prohibited future-data forms and invalid strategy structure, complementing established lookahead-analysis practice [7]. Runtime checks preserve keys, row count, ordering, dtypes, and array lengths. Prefix-causality checks test whether appending future rows changes an earlier output prefix. Ownership checks prevent strategy code from overwriting framework-owned fields. Execution checks apply after-close signal availability, next-open buying, the declared T+1 shift, price limits, suspensions/no-volume days, required next bars, transaction costs, and six-slot portfolio accounting. A run remains invalid when these invariants fail even if an intermediate performance number appears favorable.

### 2.4 Structured evidence and identity

Each backtest writes structured artifacts including `summary.json`, static-check output, execution stages, audit metadata, source identity, universe identity, and financial metrics. The result schema separates `ok`, completion status, contract status, objective status, stage status, and metrics. This separation prevents a compilation success or a numerically attractive but invalid run from being treated as a qualified strategy.

For replay, JSHS hashes a normalized payload containing completion and objective state, financial metrics excluding timing, strategy source and specification identities, universe identity, and contract/stage results. Paths, timestamps, run identifiers, timing, memory, and derived hashes that include the per-run output directory are excluded. The digest therefore represents deterministic financial and contract evidence rather than host-local artifact locations. This evidence packaging follows reproducible-computing, software-citation, and FAIR research-software principles [13-15].

### 2.5 Reuse scenarios

The system is useful when researchers need to search deterministic daily rules against explicit historical constraints while retaining inspectable source and execution evidence. A new rule family can reuse the template and API; a new daily panel can reuse the contracts if its schema and execution assumptions are mapped explicitly; and a different coding agent or human can call the command surface. These are secondary reuse paths. The primary supported workflow remains direct Codex interaction with JSHS.

## 3. Experimental design

### 3.1 Claim hierarchy and protocol timing

The primary experiment is a first-passage demonstration of the actual Codex workflow. Before search, the protocol froze the verbatim user request, initial template hash, one mutable strategy path, data identity, dates, universe rule, portfolio, execution, costs, strict objectives, evidence rule, and stopping rule. It explicitly set both maximum iterations and maximum search wall time to null. The protocol SHA-256 is `b0d9adf9e43bd610afcb85c4fed7c58c0c26b59683ef50d103e116d5c0f3d2fe`.

Post-discovery validation was frozen separately after the first pass. Validation protocol v2 has SHA-256 `27e8ca50c20903cdb8ac1b9876d223dfe5617bfb3e1afe861ecb0c3cfe0b2dff`. It records why a failed v1 replay comparison was corrected: compiled-plan and configuration hashes incorporated distinct output paths even though source, universe, contract stages, and financial results were identical. V2 excludes those path-dependent derived hashes consistently with the declared normalization rule. The validation protocol is not represented as a preregistration of the completed search.

The experiment ran in a dirty development worktree at commit `e1e1207109f9200451cf84f96cbd979a0adad92f`. To avoid overstating source cleanliness, the evidence is bound to individual protocol, strategy, trace, report, and data SHA-256 values rather than to the commit alone. The exact serving model, model revision, reasoning setting, seed, and token usage of the local Codex session were not exposed to the experiment. Consequently, the study evaluates one observed Codex-driven workflow, not a controlled model comparison.

### 3.2 Historical measurement contract

The target period was 2021-01-01 through 2025-12-31. The universe was obtained from a freeze-date security master by prefixes 300, 301, and 688, excluding Beijing and ST securities, for 1,956 codes. It is not point-in-time historical membership. The local Parquet panel contained 16,723,839 rows, 5,530 stocks, dates from 1990-12-19 to 2026-07-22, eight OHLCV/amount columns, and no duplicate `(trade_date, stock_code)` keys. Its SHA-256 is `204857163855950700f53b8e84a4dbdd4edad7ad052ff6f21e0ce0bdbca9b83e`.

The portfolio used CNY 1,000,000 initial capital, six equal-sized slots arranged 3 x 2, round-robin slot assignment, fill-all re-entry, and mark-to-market final closure. Signals became available after the close; purchases occurred at the next open; the T+1 shift, tradability precheck, price-limit and no-trade-day filters, and required next bar were enabled. Costs were 3 basis points commission on each side with CNY 5 minimum commission, 5 basis points sell stamp duty, and 5 basis points slippage. The strict objectives were cumulative return `>5.0`, maximum drawdown `<0.30`, and completed-trade win rate `>0.55`.

### 3.3 First-passage search

The initial source was the neutral iterative template with SHA-256 `f46d0e3bfd5fe7c46dacc79b072140e256797e980ed90e069300e260d429e648`. Codex could inspect repository source and the current iteration's artifacts but, under the frozen protocol, could not read pre-existing successful strategy source. It changed the same module after each valid `Unmet` result. Every iteration retained its source hash, decision rationale, command, metrics, status, wall time, and artifacts. Source modification stopped immediately after the first valid joint pass.

This is a longitudinal case study, not an estimate of candidate prevalence. Iterations are adaptive and statistically dependent; each uses information from earlier in-sample results. No p-value or confidence interval is assigned to the probability of search success. The elapsed development time and backtest wall time are descriptive only.

### 3.4 Deterministic replay

The frozen final source was run three times in new Python processes and distinct output directories under the original command and overrides. Exact SHA-256 equality was required for the normalized payload. Timing, peak RSS, absolute paths, timestamps, run identifiers, and the two path-dependent hashes were excluded. The replay also required source, universe, objective, static, contract, security, framework, and precheck identities to match the first-passage record.

### 3.5 Contract fault benchmark

Following mutation-testing practice [16], the contract benchmark comprised nine fault families: centered rolling use, column alignment/dtype corruption, column ownership/aliasing, future-data syntax, input-order dependence, prefix-causality violations, panel key/order corruption, signal ownership violations, and tradability/next-bar faults. Each family contained 12 modeled faults and six clean controls, yielding 108 positive and 54 negative cases. The treatment was the full declared contract layer; the baseline omitted the fault-specific detection. Sensitivity and specificity are reported with Wilson 95% intervals. The post-discovery supporting protocol has SHA-256 `2ce3c6bf56dd4cd99fc49687ff5ac1b89a29d9224124f525dd8c92c9abaee8e2`. This benchmark tests the modeled fault set, not all possible strategy defects.

### 3.6 Internal equivalence and component performance

Because JSHS is a dedicated engine, performance is evaluated against transparent internal reference implementations rather than unrelated backtesting frameworks with different semantics. Seven synthetic workloads cover index construction, selection kernels, quote access, and end-to-end selection at 258,048 or 774,144 rows. Each case uses 20 paired measurements after warm-up and calibration. Timing is seconds per call; peak RSS is sampled every 5 ms; ratios are panel-native/reference. Exact canonical-output equality is a prerequisite for interpreting a pair. Geometric mean ratios and paired bootstrap 95% intervals summarize the measurements, consistent with established guidance on rigorous managed-runtime benchmarking [17,18]. There is no universal speed threshold.

### 3.7 Real-command scaling

A post-discovery protocol froze the already discovered rule source and measured the actual `codex_strategy.py backtest` command over 2025, 2024-2025, 2023-2025, and 2021-2025. Every window ran three times in a new process tree and output directory. The timing boundary includes process startup, protected worker startup, data loading, contracts, feature/signal computation, selection, portfolio accounting, metrics, and artifact writing. Round order varied; OS file cache was not flushed. Wall time and 50-ms process-tree RSS are reported as medians and observed ranges. The four periods are scaling windows, not independent profitability tests, so their returns are not compared.

## 4. Results

### 4.1 Complete Codex search trajectory

All 22 iterations completed as contract-valid backtests; none was `Invalid`. Twenty-one missed at least one financial objective, and iteration 22 was the first joint pass. The trajectory was non-monotonic. For example, iteration 5 met the win-rate threshold but returned only 14.41%; iteration 11 achieved 198.50% return and 68.81% win rate but exceeded the drawdown limit; iteration 16 reached 450.70% return with 7.82% drawdown and 61.88% win rate but remained below the strict return target. Iterations 17-21 regressed or only partially recovered before the final exit-rule revision produced a pass.

| Iteration | Class | Return (%) | Drawdown (%) | Win rate (%) | Source hash prefix | Strict result |
| ---: | --- | ---: | ---: | ---: | --- | --- |
| 1 | Unmet | 20.25 | 58.67 | 32.81 | c27736b1 | Return, drawdown, win rate unmet |
| 2 | Unmet | 75.59 | 16.61 | 46.15 | cfdb3749 | Return and win rate unmet |
| 3 | Unmet | 17.53 | 22.65 | 27.92 | 95845031 | Return and win rate unmet |
| 4 | Unmet | -7.96 | 12.00 | 33.33 | 438dd067 | Return and win rate unmet |
| 5 | Unmet | 14.41 | 19.96 | 62.31 | 14836bbb | Return unmet |
| 6 | Unmet | 124.26 | 23.81 | 39.34 | 5f3473c7 | Return and win rate unmet |
| 7 | Unmet | 92.75 | 22.73 | 44.00 | fbb5f855 | Return and win rate unmet |
| 8 | Unmet | 78.22 | 18.64 | 57.78 | fdea3eae | Return unmet |
| 9 | Unmet | 85.42 | 13.00 | 54.90 | e37ab7b7 | Return and win rate unmet |
| 10 | Unmet | 221.81 | 13.53 | 62.41 | 9ed85883 | Return unmet |
| 11 | Unmet | 198.50 | 35.27 | 68.81 | 9cd8a74a | Return and drawdown unmet |
| 12 | Unmet | 220.88 | 12.61 | 70.09 | 0f8d4996 | Return unmet |
| 13 | Unmet | 203.37 | 42.52 | 41.86 | ad8ea2a6 | All three unmet |
| 14 | Unmet | 195.85 | 11.36 | 68.70 | 56cb348e | Return unmet |
| 15 | Unmet | 221.11 | 12.52 | 68.57 | eb42ed09 | Return unmet |
| 16 | Unmet | 450.70 | 7.82 | 61.88 | 4b4bedcf | Return unmet |
| 17 | Unmet | 329.19 | 14.22 | 59.80 | 0786223b | Return unmet |
| 18 | Unmet | 341.38 | 17.30 | 68.18 | 260c3ccf | Return unmet |
| 19 | Unmet | 226.93 | 17.27 | 56.98 | d5a3dfec | Return unmet |
| 20 | Unmet | 435.48 | 9.63 | 65.19 | 19ac594a | Return unmet |
| 21 | Unmet | 391.41 | 12.44 | 65.12 | 9c145b63 | Return unmet |
| 22 | Passed | 506.00 | 7.45 | 65.19 | c8458d33 | All strict objectives passed |

The final run's exact cumulative return was 506.0041%, maximum drawdown 7.4478%, and completed-trade win rate 65.1934%. It contained 181 completed trade segments with mean segment return 5.9195% and produced signals for 1,869 stocks. The whole search elapsed 20,093.782 s, including 604.916 s of recorded backtest wall time. Those values describe one interactive run and should not be interpreted as a fixed resource requirement.

![Figure 2. Complete first-passage trajectory for cumulative return, maximum drawdown, and completed-trade win rate. Green marks the only Passed iteration; no iteration or search-time budget was imposed.](figures/figure_2_search_trace.png)

### 4.2 Exact replay

All three isolated replays matched the first-passage normalized digest `8d170abce8fae6cde833d2217e0bcf16b18d965d5c96dc79638c123e79716981`. Each replay reproduced the final metrics, 1,956-code universe hash, source hash, strategy-spec hash, objective status, and stage results exactly. Replay wall times varied from 21.33 to 26.88 s and peak RSS varied from 5.72 to 6.62 GiB, which is why resource measurements are excluded from the deterministic financial digest.

### 4.3 Real-command scaling

All 12 scaling runs were valid. Within each window, three normalized digests collapsed to one exact value; the five-year digest was identical to the first-passage replay digest. Median wall time increased from 16.25 s for 2025 to 23.87 s for 2021-2025. Median process-tree RSS increased from 3.48 to 6.58 GiB. Target-row throughput rose with the larger windows because fixed startup, context, and framework costs were amortized; this does not imply linear scaling outside the measured range.

| Window | Target days | Target rows | Context rows | Wall median (range), s | RSS median, GiB | Target rows/s |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| 2025 | 243 | 461,540 | 1,178,889 | 16.25 (14.91-17.70) | 3.48 | 28,410 |
| 2024-2025 | 485 | 908,569 | 1,598,367 | 17.52 (15.76-17.80) | 4.59 | 51,861 |
| 2023-2025 | 727 | 1,329,479 | 1,961,950 | 17.66 (17.17-23.48) | 5.62 | 75,269 |
| 2021-2025 | 1,212 | 1,985,663 | 2,460,733 | 23.87 (21.59-25.34) | 6.58 | 83,189 |

![Figure 3. Descriptive scaling of the real backtest command for four historical windows. Each point summarizes three isolated process-tree runs of the same frozen rule strategy; profitability is not compared across windows.](figures/figure_3_real_workflow_scaling.png)

### 4.4 Contract conformance

The full contract layer detected every modeled positive and accepted every negative control: sensitivity 1.000 (Wilson 95% interval 0.966-1.000) and specificity 1.000 (0.934-1.000). The baseline accepted the controls but detected none of the inserted faults. Each of the nine treatment families produced 12 true positives, six true negatives, zero false positives, and zero false negatives. The result establishes coverage of the frozen mutations only.

| Evaluation | TP | FN | TN | FP | Sensitivity (95% Wilson) | Specificity (95% Wilson) |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| Full JSHS contracts | 108 | 0 | 54 | 0 | 1.000 (0.966-1.000) | 1.000 (0.934-1.000) |
| Fault-specific checks omitted | 0 | 108 | 54 | 0 | 0.000 (0.000-0.034) | 1.000 (0.934-1.000) |

### 4.5 Internal equivalence and workload-dependent performance

All 140 paired measurements had exact canonical-output equality. The selection-only kernels favored panel-native execution, with wall-time ratios 0.432 and 0.411 for medium and large cases. Index construction was slower at 1.383 and 1.471. Quote access was near parity at 1.014. When eligibility preparation was included, end-to-end selection ratios were 1.125 and 1.225. Thus the optimized selection kernel does not imply that the complete selection path is faster; preparation and index costs remain visible targets for optimization.

| Case | Rows | Wall ratio (95% bootstrap interval) | CPU ratio | RSS ratio | Exact pairs |
| --- | ---: | --- | ---: | ---: | ---: |
| K1 index medium | 258,048 | 1.383 (1.343-1.423) | 1.373 | 1.107 | 20/20 |
| K2 index large | 774,144 | 1.471 (1.451-1.492) | 1.474 | 1.173 | 20/20 |
| K3 selection kernel medium | 258,048 | 0.432 (0.424-0.440) | 0.434 | 1.132 | 20/20 |
| K4 selection kernel large | 774,144 | 0.411 (0.403-0.421) | 0.408 | 1.262 | 20/20 |
| K5 quote large | 774,144 | 1.014 (0.988-1.040) | 1.019 | 1.361 | 20/20 |
| K6 selection end-to-end medium | 258,048 | 1.125 (1.078-1.169) | 1.117 | 0.989 | 20/20 |
| K7 selection end-to-end large | 774,144 | 1.225 (1.196-1.255) | 1.233 | 0.954 | 20/20 |

![Figure 4. Paired panel-native/reference ratios for wall time, process CPU time, and peak RSS. Values below one favor panel-native; every plotted pair first passed exact output equality.](figures/figure_4_performance_ratios.png)

## 5. Impact and reuse

JSHS makes a coding agent useful in strategy research without turning the agent into the accounting authority. Codex proposes and revises source; the engine owns causal execution, transaction costs, tradability, portfolio state, and evidence. This division lets the agent exploit high-throughput code generation and domain-informed hypothesis construction while keeping every accepted result traceable to deterministic rules and a frozen measurement contract.

The complete trajectory also provides more useful engineering information than a single showcase strategy. It shows that objectives conflict, improvements are non-monotonic, and a fast component does not guarantee a fast end-to-end loop. For this use case, backtest latency and memory determine how quickly valid evidence can be returned to Codex. The real-command scaling experiment therefore complements, rather than replaces, component microbenchmarks.

Researchers can reuse the software for other deterministic daily rule families by supplying a compatible data adapter and explicitly defining universe, signal timing, fills, costs, and portfolio semantics. The contract benchmark can be extended with new fault families. The reference implementations provide an internal equivalence oracle when panel-native kernels are changed. These reuse paths preserve the central requirement that a financial result is meaningful only after the corresponding run passes its causal and structural contracts.

## 6. Limitations and threats to validity

The first-passage result is in-sample. Codex observed and adapted to repeated 2021-2025 results, creating substantial data-snooping and backtest-overfitting risk [9,10,12]. The final 506% return is not an estimate of expected future performance. There is no holdout, walk-forward, multiple-testing correction, or live-trading validation in this study. The software demonstrates historical rule search and auditability, not investment efficacy.

One adaptive search cannot estimate how rare qualified strategies are or how often Codex will succeed on another request. The 21 `Unmet` candidates are dependent proposals from one evolving process, not independent Bernoulli trials. The absence of a search budget avoids arbitrary right-censoring of this run, but it also means resource use is open-ended. Future studies should repeat frozen requests across independent sessions, markets, rule families, and point-in-time data if a general success-rate claim is desired.

The security universe uses a freeze-date master rather than historical point-in-time membership. Survivorship, listing-status, and delisting bias are therefore not excluded [11]. Source-native prices and corporate actions were not independently reconstructed. Only daily OHLCV and the declared execution approximation were evaluated; market impact, queue priority, liquidity capacity, intraday path, and tax/account-specific effects are outside scope.

The experiment does not isolate Codex's financial knowledge from its coding ability, templates, human-provided objective, or iterative access to results. Exact serving model identity and sampling controls were unavailable. The study therefore must not be cited as a benchmark of one model, a comparison with humans, or proof that financial knowledge caused the pass.

The contract benchmark contains modeled faults and can miss unmodeled semantic errors. Static and runtime checks reduce known causal and structural failures but are not a security sandbox. Generated Python is trusted local code and should be reviewed before execution in sensitive environments.

Performance was measured on one Windows 11 host with 16 physical cores, 24 logical CPUs, and approximately 15.7 GiB memory, using Python 3.12.5, pandas 2.3.1, NumPy 2.4.6, PyArrow 23.0.1, and Numba 0.65.1. The component benchmark uses synthetic panels and internal references; the scaling study has only three runs per window and did not flush the OS file cache. Ratios and absolute resource values are workload- and host-specific. No cross-framework or cross-platform superiority is claimed.

Finally, the search ran in a dirty worktree. Although individual sources, protocols, reports, and the data panel are hash-bound, a public archival release still needs to package the reviewed source and reproducibility artifacts under an immutable DOI. Author metadata and public release fields remain to be supplied before submission.

## 7. Conclusions

JSHS is a Codex-driven development system for deterministic rule strategies, not a predictive model and not merely a generic external-author interface. It turns a natural-language historical objective into an auditable loop of source generation, contract-checked backtesting, evidence inspection, and first-passage stopping. In the frozen case study, the loop required 22 valid iterations before one candidate jointly exceeded 500% cumulative return, stayed below 30% drawdown, and exceeded 55% completed-trade win rate. The final source replayed exactly three times; modeled contracts achieved 108/108 fault detection with 54/54 clean controls; internal references matched in all 140 performance pairs; and the real command completed the five-year, 1.99-million-target-row workload in a median 23.87 s with 6.58 GiB median peak RSS.

These results support the software claim that Codex can drive a reproducible historical rule-search workflow through a dedicated, deterministic backtesting engine. They do not establish future profitability, general search success, or universal performance advantage. That distinction is central to both the design and responsible use of the system.

## Declarations

### Code and data availability

The software is licensed under MIT. The public repository URL, reviewed release tag, and archival DOI must be inserted before submission. The reproducibility package should include the frozen protocols, generated strategy, trace, validation reports, figure-generation code, and hashes. The local market panel cannot be redistributed unless its source license permits it; the manifest and SHA-256 permit identity checking by authorized users. Vendor credentials, private strategies, and host-specific paths must not be published.

### Funding

[FUNDING STATEMENT]

### Declaration of competing interest

[COMPETING-INTEREST STATEMENT]

### Ethics and financial disclaimer

The study involved no human participants or personal data. All strategies and historical results are research-software demonstrations, not investment advice, a performance promise, or a recommendation to trade.

### Declaration of generative AI and AI-assisted technologies

During preparation of this work, the authors used OpenAI Codex to inspect repository code, edit strategy and manuscript files, run local experiments, extract results, generate figures, and assist with language drafting. The authors reviewed and edited the outputs and take full responsibility for the publication.

### CRediT author statement

[AUTHOR-SPECIFIC CRediT ROLES]

## References

[1] Meyer B. Applying Design by Contract. Computer. 1992;25(10):40-51. https://doi.org/10.1109/2.161279.

[2] OpenAI. Codex CLI: Inspect, edit, and run code from your terminal. https://learn.chatgpt.com/docs/codex/cli (accessed 2026-08-12).

[3] Backtrader project. Backtrader documentation. https://www.backtrader.com/docu/ (accessed 2026-08-11).

[4] Zipline Reloaded contributors. Zipline Reloaded documentation. https://zipline.ml4trading.io/ (accessed 2026-08-11).

[5] Polakow O. vectorbt documentation. https://vectorbt.dev/ (accessed 2026-08-11).

[6] Yang X, Liu W, Zhou D, Bian J, Liu TY. Qlib: An AI-oriented Quantitative Investment Platform. arXiv:2009.11189. 2020.

[7] Freqtrade contributors. Lookahead analysis. https://www.freqtrade.io/en/stable/lookahead-analysis/ (accessed 2026-08-11).

[8] Microsoft Research. RD-Agent: Research and Development Agent. https://github.com/microsoft/RD-Agent (accessed 2026-08-11).

[9] White H. A Reality Check for Data Snooping. Econometrica. 2000;68(5):1097-1126. https://doi.org/10.1111/1468-0262.00152.

[10] Bailey DH, Borwein JM, Lopez de Prado M, Zhu QJ. The Probability of Backtest Overfitting. Journal of Computational Finance. 2017;20(4). https://doi.org/10.21314/JCF.2016.322.

[11] Brown SJ, Goetzmann W, Ibbotson RG, Ross SA. Survivorship Bias in Performance Studies. Review of Financial Studies. 1992;5(4):553-580. https://doi.org/10.1093/rfs/5.4.553.

[12] Harvey CR, Liu Y, Zhu H. ... and the Cross-Section of Expected Returns. Review of Financial Studies. 2016;29(1):5-68. https://doi.org/10.1093/rfs/hhv059.

[13] Wilson G, Aruliah DA, Brown CT, et al. Best Practices for Scientific Computing. PLOS Biology. 2014;12(1):e1001745. https://doi.org/10.1371/journal.pbio.1001745.

[14] Smith AM, Katz DS, Niemeyer KE, FORCE11 Software Citation Working Group. Software Citation Principles. PeerJ Computer Science. 2016;2:e86. https://doi.org/10.7717/peerj-cs.86.

[15] Lamprecht AL, Garcia L, Kuzak M, et al. Towards FAIR Principles for Research Software. Data Science. 2020;3(1):37-59. https://doi.org/10.3233/DS-190026.

[16] Jia Y, Harman M. An Analysis and Survey of the Development of Mutation Testing. IEEE Transactions on Software Engineering. 2011;37(5):649-678. https://doi.org/10.1109/TSE.2010.62.

[17] Georges A, Buytaert D, Eeckhout L. Statistically Rigorous Java Performance Evaluation. Proceedings of OOPSLA. 2007:57-76. https://doi.org/10.1145/1297027.1297033.

[18] Kalibera T, Jones R. Rigorous Benchmarking in Reasonable Time. Proceedings of ISMM. 2013:63-74. https://doi.org/10.1145/2464157.2464160.
