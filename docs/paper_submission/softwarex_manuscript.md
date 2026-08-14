# JSHS: A Codex-Operated Iterative Engineering System for Rule-Based Strategy Development

**Authors:** [AUTHOR NAMES]

**Affiliations:** [AFFILIATIONS]

**Corresponding author:** [NAME, POSTAL ADDRESS, EMAIL]

## Abstract

JSHS turns manual rule-strategy search into a Codex-operated generate-evaluate-revise workflow. Codex edits one deterministic rule module; JSHS supplies stable commands, a deterministic domain evaluator, structured evidence, `Invalid`/`Unmet`/`Passed` feedback, and first-passage stopping. One open-ended 2021-2025 case retained 21 valid unmet candidates before candidate 22 first passed all historical targets. Replay, modeled-fault, exact-output, sensitivity, and real-command measurements characterize evaluator reliability and operating cost. The case demonstrates reachability and process auditability, not future profitability, search success probability, human-productivity superiority, general Codex superiority, or independent reproducibility of the adaptive search.

**Keywords:** coding agent; iterative engineering; rule-based strategy; quantitative backtesting; first-passage search; research software

## Code metadata

| Nr | Code metadata description | Metadata |
| --- | --- | --- |
| C1 | Current code version | `JSHS V1 research snapshot`; evaluated source tree `e59a9e46584d951862710575678ab6fa4dfa63a7`; publication tag pending |
| C2 | Permanent link to code/repository used for this code version | `[GITHUB REPOSITORY URL - REQUIRED BEFORE SUBMISSION]` |
| C3 | Legal code license | MIT License (`LICENSE`) |
| C4 | Code versioning system used | Git |
| C5 | Software code languages, tools and services used | Python 3.11+; NumPy; pandas; OpenAI Codex as an external candidate-generation service |
| C6 | Compilation requirements, operating environments and dependencies | Windows 11 evaluation host; Python >=3.11; dependencies and licensed daily OHLCV panel described in the snapshot |
| C7 | If available, link to developer documentation/manual | `[DEVELOPER DOCUMENTATION URL - REQUIRED BEFORE SUBMISSION]` |
| C8 | Support email for questions | `[SUPPORT EMAIL - REQUIRED BEFORE SUBMISSION]` |

The public `jshs` 0.1.0a1 wheel is an alpha library, not the evaluated V1 artifact. The release cited by C1-C2 must contain the complete evaluated source, frozen protocols, final strategy, non-sensitive reports, figure code, tests, and hash manifest. The immutable release tag and archival DOI are recorded in the accompanying submission metadata once the public GitHub snapshot exists.

## 1. Motivation and significance

Most backtesting tools evaluate a strategy that already exists. Backtrader and Zipline provide event-driven or pipeline execution; vectorbt provides vectorized analysis; Qlib emphasizes machine-learning models and data workflows [3-6]. Freqtrade's lookahead analysis detects selected future-data patterns in strategies [7]. RD-Agent is a broader agentic research-and-development framework [8]. These systems are valuable, but none defines the same product boundary as JSHS: managing repeated generation and evaluation of deterministic rule strategies under one domain-specific measurement contract until a valid candidate first satisfies all historical objectives.

The development bottleneck is not simply backtest speed. A researcher repeatedly proposes a rule, runs it, determines whether the run was trustworthy, identifies which requirements failed, changes the rule, and tries again. Generic completion text or a few financial metrics do not reliably distinguish a broken candidate from a valid but unsuccessful one. Once a coding agent can inspect files, edit code, and run local tools [2], the key systems problem becomes the feedback interface between candidate generation and domain evaluation.

JSHS addresses that interface. It is purpose-built for daily rule strategies rather than a general autonomous-research platform. Its contribution has three layers:

- a specialized Codex-operated loop that converts a natural-language historical objective into repeated candidate generation, evaluation, revision, and first-passage stopping;
- a trustworthy evaluator that maps each attempt to `Invalid`, `Unmet`, or `Passed` and returns the evidence needed for the next action; and
- an implemented system whose actual first-passage workflow, evaluator behavior, replay evidence, sensitivities, and operational cost are measured.

Contracts, panel-native execution, normalized artifacts, and microbenchmarks are mechanisms that support these contributions. They are not presented as independent universal methods. JSHS fits no return predictor and does not infer that an in-sample `Passed` result will remain profitable.

| System | Primary role | JSHS-specific difference |
| --- | --- | --- |
| Backtrader / Zipline / vectorbt | Evaluate or analyze a supplied strategy | JSHS manages repeated candidate development and stopping |
| Qlib | ML-oriented data, modeling, and research platform | JSHS targets inspectable deterministic rule modules |
| Freqtrade lookahead analysis | Detect selected future-data patterns | JSHS combines causality with alignment, ownership, tradability, costs, and objective state |
| RD-Agent | General agentic R&D workflow | JSHS supplies a quantitative-domain evaluator and three-state feedback protocol |

## 2. Software description

### 2.1 Software architecture and user interaction

The user starts with a concrete request, for example: “2021-2025, ChiNext and STAR Market, cumulative return >500%, maximum drawdown <30%, and completed-trade win rate >55%.” The dates, universe, execution rules, costs, portfolio, and strict inequalities form a measurement contract. Codex then edits one strategy source file and invokes the canonical backtest command. The command writes `summary.json` plus supporting artifacts. Codex reads the result and either repairs, revises, or stops.

![Figure 1. JSHS workflow. Codex is an external candidate generator; JSHS evaluates the current rule source and branches explicitly to Invalid, Unmet, or Passed. Invalid and Unmet return to source revision, whereas Passed stops source modification and preserves the first-passage evidence.](figures/figure_1_workflow.png)

The normal command-line experience is intentionally compact. A completed run reports its state, objective checks, core metrics, failed stage if any, and output location. The full evidence remains machine-readable. A user or Codex can decide the next action from the state without treating a compiler success or attractive intermediate metric as a qualified strategy.

### 2.2 Three-state feedback protocol

`Invalid` means that the attempt cannot support financial interpretation. Examples include prohibited future access, schema corruption, misaligned output, framework-field ownership violations, failed execution checks, a worker failure, or an unparsable generated module. The next action is implementation repair.

`Unmet` means that the candidate completed a contract-valid backtest but failed at least one strict historical objective. The next action is a rule or hypothesis revision informed by the metric vector and per-objective checks.

`Passed` means that the backtest is valid and every strict objective passes. JSHS then applies first-passage stopping: source modification ends and the protocol, source, metrics, stages, and identities are retained.

![Figure 2. The JSHS three-state evaluator protocol. State semantics, returned evidence, and prescribed next actions are separated so invalid runs are repaired, valid unmet runs are revised, and the first valid pass terminates the search.](figures/figure_2_state_protocol.png)

### 2.3 Agent visibility and control boundary

JSHS does not embed Codex in the backtest engine. In normal use, Codex operates against the repository and can inspect the current source, relevant framework documentation, commands, and retained artifacts. The original 22-candidate case occurred in one continuing local Codex conversation, so Codex could also use prior conversational context; it was prohibited from reading a pre-existing successful strategy source. Exact service-model revision, seed, reasoning setting, hidden provider state, and token use were not exposed, and the conversation was not designed as an isolated stochastic replication. The adaptive generation process is therefore not claimed to be exactly reproducible.

### 2.4 Termination and audit evidence

The state transition is deterministic given a completed backtest summary and strict objectives. `Invalid` never advances on financial performance. `Unmet` permits another candidate. `Passed` terminates source modification. Normal strategy development has no default iteration or search-time ceiling: a per-run worker timeout isolates infrastructure faults but is not a search budget. User cancellation or infrastructure failure may stop a run, but neither is reclassified as a research result.

Each attempt records source identity, command, stages, contract status, objective checks, metrics, and artifacts. Replay uses a normalized digest that excludes paths, timestamps, timing, memory, run identifiers, and path-derived hashes. This supports exact comparison of financial and contract evidence while avoiding false differences from output-directory names.

### 2.5 Candidate authoring interface

A strategy is a Python module that subclasses `BaseStrategy`. It declares metadata, computes causal features from a read-only `PanelView`, and returns aligned `FeatureBatch` and `SignalBatch` objects. Entries, exits, and ranking are explicit deterministic expressions over daily OHLCV and declared cross-sectional aggregates. There is no fit step, label, trained model, serialized predictor, or hidden parameter optimizer.

The command surface has six verbs: `capabilities`, `fields`, `scaffold`, `check`, `backtest`, and `validate`. Ordinary iteration centers on `backtest`. Discovery verbs are used when optional data or execution capabilities are needed; `validate` is reserved for explicit promotion or sealed validation.

### 2.6 Deterministic evaluator

`PricePanel` normalizes the market panel and fixes security offsets and chronological row identity. `PanelView` exposes read-only aligned arrays; strategy output enters typed feature and signal batches; deterministic cross-sectional selection produces a `SelectionBatch`; and `QuoteStore` plus the portfolio engine apply fills, costs, holdings, and net asset value. The engine, rather than Codex, owns the interpretation of the submitted source.

The evaluator checks three supporting layers. Static and behavioral checks reject known future-data forms and prefix-causality violations. Data contracts preserve keys, row order, dtypes, lengths, and framework-owned columns. Execution contracts apply signal availability, buying and selling timestamps, T+1, price limits, suspension/no-volume filters, required next bars, transaction costs, and six-slot accounting. These checks are summarized into the three workflow states instead of becoming the paper's central contribution.

### 2.7 Execution semantics

The evaluated case used after-close signals, next-open purchases, and same-date official-close exits. For ChiNext and STAR Market stocks, the latter is interpreted as participation in the boards' after-hours fixed-price mechanism at the official closing price, not as an order submitted before the closing price was known. This interpretation removes price foreknowledge only if a post-close order can participate in that mechanism. The engine does not model after-hours order-book liquidity, queue priority, capacity, or partial fills. The following-open sensitivity therefore provides a stricter executable alternative rather than an admission that the baseline mechanically reads a future bar.

### 2.8 Evidence and release identity

The evaluated V1 system is larger than the current public `jshs` 0.1.0a1 wheel. `MANIFEST.in` prunes the engine, strategies, tools, tests, and internal documentation, and `pyproject.toml` packages only `src/jshs`. Open-sourcing that alpha wheel alone would not resolve the artifact mismatch.

Submission therefore requires a reviewed research snapshot containing the evaluated V1 source, frozen protocols, first-passage strategy, non-sensitive reports, figure code, tests, and a manifest of hashes. Licensed market data may remain authorization-gated, with acquisition instructions, schema, manifest, and SHA-256. This snapshot, not the alpha wheel, must receive the immutable release tag and archival DOI cited by the article.

## 3. Illustrative examples

### 3.1 Evaluation questions and design

The implemented software is illustrated through one real development case and supporting evaluator measurements. The evaluation is organized around three system questions.

| Question | Evidence | Supported inference |
| --- | --- | --- |
| RQ1: Can the workflow continue from a neutral template to a first valid joint pass while preserving every attempt? | Frozen open-ended 22-candidate case | Reachability and process auditability for one task |
| RQ2: Does the evaluator provide stable and fault-sensitive evidence for iteration? | Same-workspace and clean-source replays, trading sensitivities, modeled faults, and exact-output pairs | Determinism and tested coverage within the declared environment and fault model |
| RQ3: Is the canonical command operationally usable on the real panel sizes exercised by the workflow? | Twelve isolated full-command runs over four date windows | Observed latency, memory, and scaling boundaries on one host |

### 3.2 Real development case

The pre-search protocol froze the verbatim objective, initial neutral template, one mutable strategy path, 2021-2025 dates, universe rule, portfolio, execution, costs, strict objectives, evidence rule, and first-passage stop. It imposed no maximum iteration count or search wall time. The case answers: can the implemented workflow carry one real rule-development task from an initial template to a first contract-valid historical pass while retaining the full process?

This design does not estimate search efficiency. The 22 candidates are adaptive and dependent; there is one starting point, one target, and one continuing Codex conversation. The result is a reachability demonstration and process audit, not a success-rate estimate, expected-iteration estimate, or generalization guarantee.

### 3.3 Evaluator verification and sensitivities

The final source was replayed three times in distinct processes and output directories in the original workspace. A second replay exported a clean source tree with `git archive`, added only hash-bound overlays and the same licensed panel, and ran without `.git` metadata. This is classified as clean-source same-host repeatability, not independent reproduction.

Trading sensitivity changes exit timing (`signal_close` versus `next_open`) and the fixed sell stamp-duty rate (5 versus 10 basis points). China reduced securities transaction stamp duty from 10 to 5 basis points on 2023-08-28; because the engine accepts one fixed rate per run, the 10-basis-point result is a conservative bound rather than an exact date-segmented historical tax replay.

A modeled-fault benchmark covers nine developer-designed mutation families, 108 positive cases, and 54 clean controls. It tests static syntax, behavioral invariance, data structure, ownership, and trading semantics. It does not cover dynamically constructed future access, malicious code, or external-resource abuse. Internal reference comparisons test canonical-output parity.

### 3.4 Operational measurement and claim boundary

The full canonical command was run three times for each of four target windows while holding strategy, universe rule, costs, six-slot portfolio, and 250-trading-day context offset fixed. Measurements include process-tree wall time and peak resident memory. They characterize the implemented command on one Windows host; they are not cross-framework benchmarks. Internal K1-K7 measurements diagnose panel-native components but remain supporting implementation evidence in the supplement.

The study does not compare JSHS with a human developer, a generic coding-agent workflow, or an alternative backtest system. It therefore evaluates workflow realization, evaluator dependability, and operational feasibility, not a causal productivity advantage. A short-budget feedback-format experiment was attempted but excluded after a post-run audit found systematic external generation failures; the exclusion record and corrective gate are documented in the supplement and contribute no result.

### 3.5 Observed 22-candidate trajectory

All 22 attempts completed as contract-valid backtests; there were no `Invalid` candidates. Twenty-one were `Unmet`, and round 22 was the first `Passed` candidate. The trajectory was non-monotonic. Round 5 met the win-rate target but returned 14.41%. Round 11 produced 198.50% return and 68.81% win rate but exceeded the drawdown limit. Round 16 reached 450.70% return with 7.82% drawdown and 61.88% win rate, leaving only the return objective unmet. Round 22 produced 506.0041% cumulative return, 7.4478% maximum drawdown, 65.1934% completed-trade win rate, and 181 completed trade segments after declared costs.

| Round | Source hash prefix | Return (%) | Drawdown (%) | Win rate (%) | Interpretation |
| ---: | --- | ---: | ---: | ---: | --- |
| 5 | `14836bbb` | 14.41 | 19.96 | 62.31 | Valid; return remained unmet |
| 11 | `9cd8a74a` | 198.50 | 35.27 | 68.81 | Valid; return and drawdown unmet |
| 16 | `4b4bedcf` | 450.70 | 7.82 | 61.88 | Valid; only return unmet |
| 22 | `c8458d33` | 506.00 | 7.45 | 65.19 | First valid joint pass |

![Figure 3. The complete observed 22-candidate trajectory, shown as aligned return, drawdown, and win-rate panels. The trace documents one adaptive process; it does not estimate success probability or expected search length.](figures/figure_3_search_trace.png)

The trace shows why a single generated strategy or one parameter change is not an adequate description of the task. It does not show that JSHS generally finds a passing strategy in 22 rounds. The final modification also used detailed in-sample trade behavior, which reinforces the data-snooping limitation.

### 3.6 Repeatability and execution sensitivity

The three original-workspace replays produced one exact normalized digest, `8d170abce8fae6cde833d2217e0bcf16b18d965d5c96dc79638c123e79716981`. The clean-source same-host replay produced the same digest from commit `32853ad1b383aff927ab5335473770a9aefb3dce`, tree `e59a9e46584d951862710575678ab6fa4dfa63a7`, and hash-bound overlays. These tests establish deterministic evaluation on the same host and licensed data. They do not reproduce the 22-step adaptive search and are not independent third-party reproduction.

| Exit / sell-tax variant | Return (%) | Drawdown (%) | Win rate (%) | Strict result |
| --- | ---: | ---: | ---: | --- |
| Official close, 5 bp | 506.00 | 7.45 | 65.19 | Passed |
| Following open, 5 bp | 308.61 | 12.69 | 58.72 | Return unmet |
| Official close, fixed 10 bp | 496.94 | 7.48 | 65.19 | Return unmet |
| Following open, fixed 10 bp | 302.64 | 12.80 | 58.72 | Return unmet |

The financial threshold pass is sensitive to both execution timing and transaction cost. This limits interpretation of the selected strategy; it does not invalidate the software workflow result.

### 3.7 Evaluator support and operational feasibility

| Evidence | Observed result | Interpretation boundary |
| --- | --- | --- |
| Same-workspace replay | 3/3 exact normalized digests | Repeatable evaluator on the original host and data |
| Clean-source replay | 1 exact digest from an exported tree on the same host | Source-export repeatability, not independent reproduction |
| Modeled contract benchmark | 108/108 faults rejected; 54/54 controls accepted | Complete only for nine developer-designed fault families |
| Panel-native/reference parity | 140/140 canonical-output pairs exact | Internal equivalence for the exercised K1-K7 cases |
| Full canonical command | 12/12 runs completed; median 16.25-23.87 s and 3.48-6.58 GiB | Operational measurements on one Windows host |

The contract benchmark sensitivity was 1.000 (Wilson 95% interval 0.966-1.000) and specificity was 1.000 (0.934-1.000). The operationally relevant end-to-end selection cases were slower than their internal references: wall-time ratios were 1.125 for 258,048 rows and 1.225 for 774,144 rows. Faster selection kernels were offset by index construction and quote access, so panel-native execution is not claimed as a universal acceleration.

Twelve isolated real-command runs covered 0.46-1.99 million target rows. Reported target-row throughput increased from 28,410 to 83,189 rows/s because fixed startup, loading, and context costs were amortized over longer windows; the system does not become intrinsically faster as the requested period grows.

![Figure 4. Real-command scaling across four target windows. Each point summarizes three isolated runs of the same strategy and measurement contract. Longer windows show greater wall time and memory; the apparent throughput increase reflects amortization of fixed startup, loading, and context costs.](figures/figure_4_operational_scaling.png)

## 4. Impact

### 4.1 Practical impact

The main practical value of JSHS is organizational. Strategy development becomes a repeatable engineering loop with one source of truth, explicit evaluator states, stable commands, preserved attempts, and a stopping rule. The coding agent can spend its effort on hypothesis and rule revision while the system owns validity and measurement. This replaces repeated manual command assembly and ad hoc result interpretation with a machine-readable protocol. Humans or other coding agents can use the same command interface, but this study evaluates one Codex-operated case only and does not quantify total developer-time savings.

### 4.2 Limitations and validity boundaries

The strongest limitation is adaptive in-sample reuse. The final 506% return is not an estimate of expected future performance. There is no holdout, walk-forward study, multiple-testing correction, capacity analysis, or live validation [9,10,12]. The freeze-date universe is not point-in-time and may contain survivorship and listing-status bias [11]. Source-native prices and corporate actions were not independently reconstructed.

Execution remains approximate. The baseline close exit relies on participation in after-hours fixed-price trading and assumes fill availability. Intraday paths, after-hours volume, partial fills, queue priority, market impact, account-specific costs, and date-segmented tax replay are outside the engine. The sensitivity table shows that the strategy's threshold classification changes under plausible alternatives.

### 4.3 Reproducibility and reuse

Reproducibility has three distinct levels. The final deterministic evaluation is repeatable in the same workspace and from a clean source export on the same host. Authorized users can rerun it if they possess the identified market panel. The Codex search trajectory is not exactly reproducible because the original serving identity, revision, seed, and hidden state were unavailable. Independent reproducibility requires a separate environment and party and remains untested.

Reuse requires the evaluated artifact, not merely the public alpha wheel. A complete open research snapshot removes the code-artifact mismatch if it contains the exact V1 source and evidence bound to the paper. Data authorization can remain separate. A user with a compatible daily panel can author a new rule family, replace the objective, or use another coding agent, but must map schema and execution assumptions explicitly.

## 5. Conclusions

JSHS is a purpose-built IT system for Codex-operated rule-strategy development. Its central contribution is not another collection of backtest boundary arguments. It is the integration of candidate generation, deterministic domain evaluation, three-state feedback, iterative revision, first-passage stopping, and preserved evidence into one operational workflow.

One 22-candidate case demonstrates reachability and process auditability without imposing an artificial search ceiling. Replay, sensitivity, fault, parity, and latency results show where the evaluator is dependable, what it costs to run, and where the selected financial result remains fragile. The supported conclusion is an auditable iterative engineering system for historical rule development, not a promise of future returns or a measured universal productivity advantage.

## Declarations

### Code and data availability

The software is licensed under MIT. Before submission, the authors must publish a reviewed V1 research snapshot on GitHub, create an immutable release tag and archival DOI, and insert those identifiers in C1-C2 and the submission metadata. The snapshot must include the evaluated source, protocols, final strategy, non-sensitive reports, figure code, tests, and a hash manifest. The current `jshs` 0.1.0a1 wheel alone is not the evaluated artifact.

The licensed market panel cannot be redistributed unless its source license permits it. Authorized users can verify the manifest and SHA-256 and rerun the final evaluation. The final source and evaluator are reusable; exact stochastic reproduction of the original 22-step Codex search is not claimed. Provider state, unexposed seed, and model-service changes may produce different candidate sequences in a new search.

### Funding

[FUNDING STATEMENT]

### Declaration of competing interest

[COMPETING-INTEREST STATEMENT]

### Ethics and financial disclaimer

The study used historical market data and software experiments and involved no human participants or personal data. The reported strategy is a research artifact, not investment advice. Historical performance does not imply future results.

### Declaration of generative AI and AI-assisted technologies

During preparation of this work, the authors used OpenAI Codex as an external coding and candidate-generation tool to inspect repository code, edit strategy and manuscript files, run local experiments, extract results, and assist with language drafting. The authors reviewed and edited the outputs and take full responsibility for the work.

### CRediT author statement

[AUTHOR-SPECIFIC CRediT ROLES]

## References

[1] Meyer B. Applying Design by Contract. Computer. 1992;25(10):40-51. https://doi.org/10.1109/2.161279.

[2] OpenAI. Codex CLI: Inspect, edit, and run code from your terminal. https://learn.chatgpt.com/docs/codex/cli (accessed 2026-08-13).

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

[17] Shanghai Stock Exchange. STAR Market trading mechanism and after-hours fixed-price trading rules. Official rules and investor-education materials. https://www.sse.com.cn/ (accessed 2026-08-13).

[18] Shenzhen Stock Exchange. ChiNext trading mechanism and after-hours pricing trading rules. Official rules and investor-education materials. https://www.szse.cn/ (accessed 2026-08-13).
