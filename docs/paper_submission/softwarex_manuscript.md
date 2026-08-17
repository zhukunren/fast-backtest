# JSHS: A Codex-Operated Workflow for Goal-Driven Rule-Strategy Production

**Authors:** Fan Jiang; Mengyao Yu; Kunren Zhu

**Affiliations:** Soochow Securities Co., Ltd., Suzhou 215000, China

**Author note:** Fan Jiang and Mengyao Yu contributed equally to this work and share first authorship.

**Corresponding author:** Kunren Zhu, Shilu Securities Business Department, Soochow Securities Co., Ltd., Gusu District, Suzhou, Jiangsu 215000, China; zhukunren01@gmail.com; ORCID: 0009-0000-2023-4187

## Abstract

JSHS operationalizes goal-driven rule-strategy production as a user-supervised Codex workflow. A user fixes historical objectives; Codex edits one deterministic module; JSHS returns `Invalid`, `Unmet`, or `Passed` evidence until first passage. One audited case required 22 candidates. In a later six-task campaign without task-level iteration or search-time limits, all tasks passed development after 28 candidates (median first passage 4), but none of the unchanged sources passed once on a sealed later period. In a 162-sample modeled benchmark, generic compile/one-execution checks detected 0/108 faults versus JSHS's 108/108; both accepted 54/54 controls. The evidence supports reachability, auditability, and separation of development qualification from validation, not profitability, independent replication, or human superiority.

**Keywords:** coding agent; agentic workflow; rule-based strategy; quantitative backtesting; first-passage development; research software

## Code metadata

| Nr | Code metadata description | Metadata |
| --- | --- | --- |
| C1 | Current code version | `JSHS V1 research snapshot`; evaluated source tree `e59a9e46584d951862710575678ab6fa4dfa63a7`; release tag `softwarex-v1.0.0`; archival DOI `https://doi.org/10.5281/zenodo.21979118` |
| C2 | Permanent link to code/repository used for this code version | `https://github.com/zhukunren/jshs-softwarex-snapshot/tree/softwarex-v1.0.0`; archived at `https://doi.org/10.5281/zenodo.21979118` |
| C3 | Legal code license | MIT License (`LICENSE`) |
| C4 | Code versioning system used | Git |
| C5 | Software code languages, tools and services used | Python 3.11+; NumPy; pandas; OpenAI Codex as an external repository-operating agent |
| C6 | Compilation requirements, operating environments and dependencies | Windows 11 evaluation host; Python >=3.11; dependencies and licensed daily OHLCV panel described in the snapshot |
| C7 | If available, link to developer documentation/manual | `https://github.com/zhukunren/jshs-softwarex-snapshot/blob/softwarex-v1.0.0/REPRODUCING.md` |
| C8 | Support email for questions | `zhukunren01@gmail.com` |

The public `jshs` 0.1.0a1 wheel is an alpha library, not the evaluated V1 artifact. The release cited by C1-C2 contains the complete evaluated source, frozen protocols, final strategy, non-sensitive reports, figure code, tests, and hash manifest. The immutable release tag is archived at `https://doi.org/10.5281/zenodo.21979118`.

## 1. Motivation and significance

Most backtesting tools assume that a strategy has already been written. Backtrader and Zipline provide event-driven or pipeline execution; vectorbt provides vectorized analysis; and Qlib emphasizes machine-learning models and data workflows [3-6]. Freqtrade's lookahead analysis detects selected future-data patterns [7]. RD-Agent is a broader agentic research-and-development framework [8]. Coding Kanban is a browser workbench for supervising CLI-based AI coding agents [19]. JSHS occupies a different product boundary: rather than a general agent-supervision workbench, it connects a repository-operating coding agent to a rule-strategy authoring interface, a domain evaluator, `Invalid`/`Unmet`/`Passed` state routing, first-passage stopping, and sealed evidence.

Traditional rule-strategy development repeatedly asks a person to translate a goal into code, assemble a backtest command, inspect failures and metrics, revise the source, and preserve the useful result. A coding agent can perform repository inspection, editing, and tool use [2], but those capabilities alone do not define when a run is interpretable, what should happen next, or which source is the first qualified result. The software problem is therefore the complete operating workflow around the agent, not the language model in isolation.

JSHS contributes that workflow for deterministic daily rule strategies:

- a user-to-Codex operating model that turns a historical objective into repeated edits of one module and real JSHS tool calls;
- an open-ended lifecycle that distinguishes implementation repair, valid rule revision, and first-passage stopping while preserving every candidate; and
- an evidence model that separates development qualification from sealed validation and distinguishes attributable measurements from unavailable quantities such as active human labor and strategy-specific token use.

The evaluator, contracts, normalized artifacts, replay tools, and performance measurements support this workflow. They are not offered as separate universal theories. The paper neither compares Codex with human developers nor assumes that coding speed establishes strategy-research productivity. It evaluates whether the implemented workflow can execute end to end, expose its process, return a development-qualified artifact, and preserve a later validation boundary. JSHS fits no return predictor and does not imply that a development `Passed` result will remain profitable.

| System | Primary role | JSHS-specific difference |
| --- | --- | --- |
| Backtrader / Zipline / vectorbt | Evaluate or analyze a supplied strategy | JSHS exposes an agent-facing author-evaluate-revise-stop workflow |
| Qlib | ML-oriented data, modeling, and research platform | JSHS produces inspectable deterministic rule modules without a fit step |
| Freqtrade lookahead analysis | Detect selected future-data patterns | JSHS couples validity checks to objective feedback and candidate lifecycle |
| RD-Agent | General agentic R&D workflow | JSHS supplies a rule-strategy tool surface and domain-specific stopping evidence |
| Coding Kanban | Browser supervision of CLI-based AI coding agents | JSHS supplies domain evaluation, state routing, and first-passage/sealed evidence |

## 2. Software description

### 2.1 Operating model

The user begins with a concrete historical request, for example: “2021-2023, ChiNext and STAR Market, cumulative return >20%, maximum drawdown <35%, and completed-trade win rate >50%.” Dates, universe, execution, costs, portfolio, and strict inequalities become fixed evaluator inputs. Codex is the repository-operating agent: it inspects local guidance, creates or edits one strategy module, invokes JSHS, reads the returned evidence, and decides whether the source needs repair or rule revision. JSHS owns tool behavior, validity, backtest semantics, result classification, and artifact persistence.

![Figure 1. JSHS control boundary. The user supplies the objective, Codex operates the repository, JSHS exposes authoring tools, the deterministic domain evaluator produces evidence, and the resulting state determines repair, revision, or first-passage return.](figures/figure_1_workflow.png)

This division is deliberate. Codex may propose hypotheses and code, but it cannot declare its own candidate valid or passed. Conversely, JSHS does not generate investment ideas. It supplies the stable domain interface that makes an agent's repeated work usable as one software process.

### 2.2 Agent-driven sequence and lifecycle

Figure 2 shows the normal sequence. The objective enters once, after which Codex uses repository state and JSHS output to continue the loop. A user remains able to clarify requirements, request continuation, cancel, or review evidence. This is user-supervised agent operation, not an unattended service. Infrastructure failure is a separate terminal condition and never becomes candidate evidence.

![Figure 2. User-Codex-JSHS sequence. Codex edits one module and invokes the real tools; JSHS returns artifacts and a three-state result. Invalid and Unmet feed the next revision, while the first Passed result returns to the user with preserved evidence.](figures/figure_2_agent_sequence.png)

Normal strategy production has no default search-iteration or total-time ceiling. A per-run worker timeout isolates a failed process, not the search. The workflow stops at the first valid joint pass, explicit user cancellation, or infrastructure failure.

### 2.3 Same-module authoring interface

A strategy is a Python module that subclasses `BaseStrategy`. It declares metadata, computes causal features from a read-only `PanelView`, and returns aligned `FeatureBatch` and `SignalBatch` objects. Entries, exits, and ranking remain explicit deterministic expressions over daily OHLCV and declared cross-sectional aggregates. There is no fit step, label, trained model, serialized predictor, or hidden optimizer.

The command surface has six verbs: `capabilities`, `fields`, `scaffold`, `check`, `backtest`, and `validate`. Ordinary iteration centers on repeated `backtest` calls against the same mutable module. Discovery verbs support optional fields or capabilities; `validate` is reserved for explicit promotion or sealed validation. Keeping one source path prevents successful candidates from becoming detached snippets or untracked chat output.

### 2.4 Feedback and first-passage stopping

`Invalid` means the attempt cannot support financial interpretation, for example because source, causality, schema, alignment, ownership, execution, or worker checks failed. The only permitted next action is repair. `Unmet` means a valid backtest failed at least one strict historical objective; metrics and per-objective checks guide rule revision. `Passed` means every objective passed on a valid run; source modification stops and the first-passage source and evidence are retained.

The state transition is deterministic given a completed summary and the strict objective definitions. Compiler success or one attractive metric is therefore insufficient to qualify a strategy. The compact state answers the lifecycle question, while detailed stages and artifacts remain available when Codex needs diagnosis.

### 2.5 Domain evaluator safeguards

`PricePanel` normalizes the market panel and fixes security offsets and chronological row identity. `PanelView` exposes read-only aligned arrays; strategy output enters typed feature and signal batches; deterministic cross-sectional selection produces a `SelectionBatch`; and `QuoteStore` plus the portfolio engine apply fills, costs, holdings, and net asset value. The engine, not Codex, interprets the submitted source.

Static and behavioral checks address known future-data forms and prefix causality. Data safeguards preserve keys, row order, dtypes, lengths, and framework-owned columns. Execution safeguards apply signal availability, buy and sell timing, T+1, price limits, suspension/no-volume filters, required next bars, costs, and six-slot accounting. These are workflow safeguards rather than the article's primary contribution.

### 2.6 Evidence and observability boundary

Each candidate records its source hash, command, stages, objective checks, metrics, timing, and artifacts. A normalized replay digest excludes paths, timestamps, timing, memory, run identifiers, and path-derived hashes. The longitudinal audit verifies source transitions, state counts, first passage, and recorded backtest timing. The multi-task audit additionally verifies contiguous per-task candidates, terminal-source hashes, the open-ended amendment, and six one-time sealed evaluations.

The audit also establishes what is unavailable. The original case ran in a continuing local Codex conversation that contained other work. Thread token counters and tool events cannot be attributed solely to strategy production; active human and Codex time were not recorded; and manual editing outside Codex was not independently instrumented. A privacy-preserving session audit categorizes user-message events without publishing conversation text. These boundaries prevent calendar gaps or thread-wide counters from being presented as productivity measurements.

### 2.7 Execution semantics

The evaluated case used after-close signals, next-open purchases, and same-date official-close exits. For ChiNext and STAR Market stocks, the latter is interpreted as participation in the boards' after-hours fixed-price mechanism at the official closing price, not as an order submitted before the closing price was known. This interpretation removes price foreknowledge only if a post-close order can participate in that mechanism. The engine does not model after-hours order-book liquidity, queue priority, capacity, or partial fills. The following-open sensitivity therefore provides a stricter executable alternative rather than an admission that the baseline mechanically reads a future bar.

### 2.8 Evidence and release identity

The evaluated V1 system is larger than the current public `jshs` 0.1.0a1 wheel. `MANIFEST.in` prunes the engine, strategies, tools, tests, and internal documentation, and `pyproject.toml` packages only `src/jshs`. Open-sourcing that alpha wheel alone would not resolve the artifact mismatch.

Submission therefore requires a reviewed research snapshot containing the evaluated V1 source, frozen protocols and amendment, the original and six campaign terminal strategies, non-sensitive candidate and sealed evidence, figure code, tests, and a manifest of hashes. Licensed market data may remain authorization-gated, with acquisition instructions, schema, manifest, and SHA-256. This snapshot, not the alpha wheel, must receive the immutable release tag and archival DOI cited by the article.

## 3. Illustrative examples

### 3.1 Evaluation questions and design

The evaluation combines two adaptive workflow observations with supporting evaluator measurements. It asks what the software process can produce and preserve, then separately asks what happened on data withheld from the six-task authoring loop.

| Question | Evidence | Supported inference |
| --- | --- | --- |
| RQ1: Can the user-Codex-JSHS loop reach and preserve first passage across declared rule families? | One 22-candidate case and a six-task open-ended campaign | Descriptive reachability and candidate trajectories in one supervised thread |
| RQ2: Do campaign terminal sources retain the development classification on a sealed later period? | One frozen 2024-2025 evaluation per terminal source | Direct temporal validation outcome for six related tasks, without population inference |
| RQ3: Is the supporting evaluator stable, fault-sensitive, and operational on the exercised workload? | Replay, sensitivities, modeled faults, parity pairs, and real-command runs | Dependability and cost within the declared environment and fault model |

Candidates are adaptive and tasks share one conversation. No human, agent-feedback, or alternative-backtester effectiveness comparison was used. The supporting contract benchmark does include an intentionally narrow generic Python compile-and-one-execution baseline; it tests whether JSHS's domain contracts expose the modeled faults, not whether one agent, feedback format, developer, or backtester is more effective. The design therefore cannot estimate a productivity effect, population success rate, expected search length, or general Codex effectiveness. A separate short-budget feedback-format experiment was excluded after 184/192 external generation calls failed; it contributes no result.

### 3.2 Workflow observations and supervision

The original longitudinal case fixed one neutral template, one mutable path, 2021-2025 dates, a six-slot portfolio, execution and costs, and strict objectives of return >500%, drawdown <30%, and completed-trade win rate >55%. Reading a pre-existing successful source was prohibited. There was no candidate or search-time maximum.

The later campaign declared six OHLCV rule families in order: momentum persistence, short reversal, low-volatility trend, volume breakout, moving-average pullback, and volatility-adjusted momentum. Each began from the neutral rule scaffold in a separate module. The fixed contract used 2021-2023 for development, 2024-2025 as a sealed period, prefixes 300/301/688, a 3 x 2 slot portfolio, next-open entries, declared close exits, commission, stamp duty, and 5 bp slippage. Development required return >20%, drawdown <35%, and win rate >50%.

The base campaign protocol initially contained an eight-candidate ceiling. While momentum candidate 8 was running and before its result was inspected, the user corrected that design because sparse valid strategies make a task-level iteration or time ceiling inconsistent with open-ended production. A timestamped, hash-bound amendment removed both ceilings, retained candidate 8 and its superseded budget terminal, reopened the task at candidate 9, and left tasks, dates, thresholds, costs, first-passage stopping, and the sealed rule unchanged. The 3,600-second worker timeout remained process fault isolation only. This procedural amendment is disclosed rather than presenting the campaign as unchanged preregistration.

Both observations ran in continuing local Codex conversations. The campaign used one supervised thread; a precheck for independent native Codex sessions failed before model output, so the six tasks are related rather than replications. Active human and Codex time, exact serving revision, strategy-specific tokens, and independently attributable manual edits remain unavailable.

### 3.3 Longitudinal first-passage case

The trace audit re-hashed every source and summary, recomputed every state, and verified contiguous iterations and first-passage stopping. All 22 source hashes were unique, establishing 21 observed source transitions. It did not infer who typed each line.

| Workflow dimension | Observation | Interpretation boundary |
| --- | --- | --- |
| Input and mutable surface | One frozen goal; one strategy path | One task and one starting template |
| Candidate lifecycle | 22 unique sources; 21 transitions | Adaptive candidates, not independent trials |
| Evaluator states | 0 `Invalid`; 21 `Unmet`; 1 `Passed` | 100% valid only for this observed case |
| Stopping | Candidate 22 was first `Passed` | Demonstrates first-passage enforcement |
| Candidate window | 20,093.782 s (5.58 h) | Calendar span, not active labor time |
| Recorded backtests | 604.916 s total; 22.155 s median; 3.01% of span | Excludes reasoning, editing, inspection, waiting, and idle time |
| User events during window | One substantive clarification; one continuation | Human-supervised; active human time unrecorded |
| Unavailable attribution | Strategy-specific tokens, tool calls, active Codex time, independent manual edits | No productivity or autonomy inference |

The trajectory was non-monotonic. Candidate 5 met the win-rate target but returned 14.41%; candidate 11 returned 198.50% but exceeded the drawdown limit; candidate 16 reached 450.70% return with 7.82% drawdown; and candidate 22 first jointly passed with 506.00% return, 7.45% drawdown, and 65.19% win rate. This was an in-sample development result, not a forecast.

![Figure 3. The complete observed 22-candidate trajectory, shown as aligned return, drawdown, and win-rate panels. The trace documents one adaptive process; it does not estimate success probability or expected search length.](figures/figure_3_search_trace.png)

The case establishes that the workflow handled repeated non-monotonic revision and stopped at the first joint pass. It does not show that other tasks will pass in 22 candidates. The final revisions used detailed in-sample trade behavior, reinforcing the data-snooping limitation.

### 3.4 Open-ended six-task campaign and sealed evaluation

All six tasks reached their first development pass. The 28 candidates were all evaluator-valid; first passage occurred at candidates 9, 3, 4, 4, 3, and 5 (median 4, range 3-9). Development returns ranged from 24.51% to 41.67%. Candidate validity here reflects a thread already familiar with the authoring interface and is not an estimated future validity rate.

| Task | First pass | Development R / DD / W (%) | Sealed R / DD / W (%) | Sealed joint result |
| --- | ---: | --- | --- | --- |
| Momentum persistence | 9 | 33.88 / 16.23 / 55.68 | -8.23 / 23.88 / 51.17 | Unmet |
| Short reversal | 3 | 40.23 / 13.76 / 60.40 | -7.80 / 34.32 / 54.67 | Unmet |
| Low-volatility trend | 4 | 24.51 / 19.17 / 56.58 | -3.78 / 26.18 / 48.48 | Unmet |
| Volume breakout | 4 | 32.09 / 15.09 / 50.17 | -32.31 / 47.05 / 42.17 | Unmet |
| Moving-average pullback | 3 | 28.15 / 15.42 / 51.82 | -5.68 / 20.72 / 46.40 | Unmet |
| Volatility-adjusted momentum | 5 | 41.67 / 20.12 / 57.26 | -5.40 / 33.33 / 49.42 | Unmet |

R, DD, and W denote cumulative return, maximum drawdown, and completed-trade win rate. Only after all six development tasks were terminal did the runner execute each unchanged source once on 2024-2025. All six sealed returns were negative, and 0/6 sources met the same joint thresholds. Momentum persistence and short reversal retained win rates above 50% but failed return; volume breakout also exceeded the drawdown ceiling.

![Figure 4. Open-ended first passage and one-time sealed outcomes for six related tasks. Every task passed the 2021-2023 development objectives, while none met the same joint thresholds on 2024-2025.](figures/figure_4_prospective_campaign.png)

The campaign supports descriptive development reachability across six declared rule families in one supervised thread. The sealed result rejects any interpretation that development qualification demonstrated temporal robustness. It also shows why JSHS treats production and validation as distinct lifecycle stages: the workflow can produce auditable candidates without converting adaptive backtests into evidence of durable alpha.

### 3.5 Supporting evaluator evidence

The final source was replayed three times in separate processes and output directories. A clean-source same-host replay exported a Git tree, added only hash-bound overlays and the licensed panel, and ran without `.git` metadata. All produced normalized digest `8d170abce8fae6cde833d2217e0bcf16b18d965d5c96dc79638c123e79716981`. These are evaluator repeatability tests, not reproductions of Codex's adaptive generation.

| Evidence | Observed result | Interpretation boundary |
| --- | --- | --- |
| Same-workspace replay | 3/3 exact normalized digests | Repeatable evaluator on the original host and data |
| Clean-source replay | 1 exact digest from an exported tree on the same host | Source-export repeatability, not independent reproduction |
| Execution and cost sensitivity | Only official-close/5 bp passed; next-open and/or 10 bp variants returned 302.64-496.94% | Selected financial classification is fragile |
| Modeled contract benchmark | Generic compile/one-execution: 0/108 faults detected; JSHS: 108/108; both accepted 54/54 controls | Incremental fault visibility for nine developer-designed families, not an alternative-backtester comparison |
| Panel-native/reference parity | 140/140 canonical-output pairs exact | Internal equivalence for the exercised K1-K7 cases |
| Full canonical command | 12/12 runs completed; median 16.25-23.87 s and 3.48-6.58 GiB | Operational measurements on one Windows host |

The generic baseline compiled each applicable sample and performed one ordinary execution, but applied none of the declared JSHS static, behavioral, data, array, or trading contracts. Its modeled-fault sensitivity was 0.000 (Wilson 95% interval 0.000-0.034), whereas JSHS sensitivity was 1.000 (0.966-1.000). Both had specificity 1.000 (0.934-1.000). This narrow contrast isolates the additional visibility supplied by the declared contracts; it is not an agent-productivity experiment or a comparison with a complete backtesting system.

Internal performance tests do not establish a speed advantage: complete panel-native selection was 12.5%-22.5% slower than its reference in the exercised cases. Twelve real-command runs covered 0.46-1.99 million target rows. Detailed fault families, sensitivity variants, parity ratios, and scaling plots are provided in the supplement.

## 4. Impact

### 4.1 Practical impact

JSHS changes the unit of interaction from “write this strategy file” to “produce and evaluate a strategy under this historical objective.” It enables research questions about whether an agent-operated rule-strategy workflow reaches first passage, how candidate state changes along the way, whether a development-qualified source survives a separately invoked validation period, and which domain contract routes a modeled failure. Codex can carry source inspection, module editing, command invocation, result reading, and revision; JSHS supplies the stable authoring surface, domain interpretation, and evidence lifecycle. The user remains responsible for the objective, supervision, evidence review, validation design, and any decision beyond historical research.

The demonstrated operational asset is an inspectable record rather than a productivity estimate. Across the two observations, JSHS retained 50 valid development-candidate evaluations (22 + 28), their source identities and state transitions, six immutable terminal-source identities, and six one-time sealed records. The contract benchmark additionally shows how 108 modeled faults are routed into explicit domain failures that generic compilation/execution did not expose. These artifacts allow a reviewer to audit first passage, negative validation, and fault handling without treating an agent's narrative as the result.

The study does not measure reduced human effort, external user outcomes, public downloads, citations, commercial deployments, or adoption. No external user cohort was observed. Humans and other agents can use the same interface, but their effectiveness was not evaluated; practical impact outside the reported repository workflows therefore remains prospective.

### 4.2 Limitations and validity boundaries

The workflow evidence comes from one longitudinal task and six sequential tasks in continuing supervised Codex conversations. The campaign tasks are related, share agent context, and are not independent replications. Its mid-study amendment removed a search ceiling before candidate-8 feedback was inspected, but the change still weakens a pure prospective characterization. The small descriptive sample cannot establish completion probability, expected candidate count, autonomous operation, or productivity relative to people or other tools. Active human time, active Codex time, strategy-specific tokens, and strategy-specific tool calls were unavailable. Calendar gaps therefore cannot be interpreted as labor.

The strongest financial limitation is adaptive in-sample reuse. The original 506% result is not an estimate of expected future performance. The campaign added a temporal holdout, and all six terminal sources failed it; this is direct evidence against treating development first passage as robustness. There is still no walk-forward study, multiple-testing correction, capacity analysis, or live validation [9,10,12]. The freeze-date universe is not point-in-time and may contain survivorship and listing-status bias [11]. Source-native prices and corporate actions were not independently reconstructed.

Execution remains approximate. The baseline close exit relies on participation in after-hours fixed-price trading and assumes fill availability. Intraday paths, after-hours volume, partial fills, queue priority, market impact, account-specific costs, and date-segmented tax replay are outside the engine. The sensitivity table shows that the strategy's threshold classification changes under plausible alternatives.

### 4.3 Reproducibility and reuse

Reproducibility has three distinct levels. The original deterministic evaluation is repeatable in the same workspace and from a clean source export on the same host. The two audits can reverify the 22-candidate trace and the campaign's 28 candidates, six terminal sources, and six sealed results. Authorized users can rerun evaluations if they possess the identified market panel. The Codex decisions cannot be recreated exactly because serving identity, revision, seed, hidden state, and isolated prompt state were unavailable. Independent reproduction by another party remains untested.

Reuse requires the evaluated artifact, not merely the public alpha wheel. The release root therefore provides `REPRODUCING.md`: verify the immutable tag/DOI and manifest first; run cache-disabled focused tests, the offline smoke, trace audit, and synthetic contract benchmark; then, only in a writable copy, add an authorized panel whose SHA-256 matches the released manifest and replay the frozen source. A new rule family should start from `scaffold`, declare its required fields and objective, use `backtest` for each same-module revision, retain every summary and source hash, and reserve `validate` for an explicitly separated validation design. Alternative agents or panels must record their identity, schema mapping, execution assumptions, deviations, and complete candidate evidence rather than claiming exact regeneration of the original Codex decisions.

## 5. Conclusions

JSHS is a purpose-built workflow for Codex-operated rule-strategy production. Its contribution is the implemented handoff from a user objective to repository operation, same-module authoring, deterministic domain evaluation, actionable state feedback, open-ended first-passage stopping, preserved evidence, and a separate sealed-validation stage. Contracts and engine checks matter because they support that lifecycle, not because the paper treats them as the main result.

One longitudinal case stopped at candidate 22; six later tasks stopped at development candidates 3-9 after 28 valid attempts in total. None of the six unchanged terminal sources met the same joint objectives on the sealed later period. The supported conclusion is that JSHS can execute and audit the objective-edit-evaluate-revise lifecycle while making development qualification and validation failure explicit. It is not a claim of future profitability, independent replication, autonomous success, or universal productivity advantage.

## Declarations

### Code and data availability

The software is licensed under MIT. The reviewed V1 research snapshot is public at `https://github.com/zhukunren/jshs-softwarex-snapshot/releases/tag/softwarex-v1.0.0` and archived at `https://doi.org/10.5281/zenodo.21979118`. The snapshot contains the evaluated source, base and amended campaign protocols, original and six campaign terminal strategies, non-sensitive candidate and sealed evidence, figure code, tests, `REPRODUCING.md`, `CITATION.cff` populated from confirmed author metadata, and a hash manifest. The current `jshs` 0.1.0a1 wheel alone is not the evaluated artifact.

The licensed market panel cannot be redistributed unless its source license permits it. Authorized users can verify the manifest and SHA-256 and rerun the final evaluation. The final source and evaluator are reusable; exact stochastic reproduction of the original 22-step Codex search is not claimed. Provider state, unexposed seed, and model-service changes may produce different candidate sequences in a new search.

### Funding

This research received no specific grant from funding agencies in the public, commercial, or not-for-profit sectors.

### Acknowledgements

The authors acknowledge Soochow Securities Co., Ltd. for supporting this research work.

### Declaration of competing interest

The authors declare that they have no known competing financial interests or personal relationships that could have appeared to influence the work reported in this paper.

### Ethics and financial disclaimer

The work used historical market data and software experiments, including operator-supervised agent workflows operated and supervised by author Kunren Zhu; it conducted no external participant study or personal-data analysis. The market data were obtained through public channels, and the authors confirm that no known copyright or redistribution obstacle prevents the described research use. The reported strategy is a research artifact, not investment advice. Historical performance does not imply future results.

### Declaration of generative AI and AI-assisted technologies

During preparation of this work, the authors used OpenAI Codex as an external coding and candidate-generation tool to inspect repository code, edit strategy and manuscript files, run local experiments, extract results, and assist with language drafting. The authors reviewed, edited, and approved the outputs and take full responsibility for the work.

### CRediT author statement

Fan Jiang: Conceptualization. Mengyao Yu: Software. Kunren Zhu: Formal analysis, Software.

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

[19] Xu Z, Hu X. Coding Kanban: A browser workbench for supervising CLI-based AI coding agents. SoftwareX. 2026;35:102919. https://doi.org/10.1016/j.softx.2026.102919.
