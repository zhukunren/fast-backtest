# SoftwareX Current-Version V2 Plan

**Status:** planning; the current checkout is not yet a publication release
**Recorded:** 2026-10-22
**Paper object:** the current V1 workspace after the execution-core refactor is frozen, audited, and released

## 1. Editorial decision

The new article should not be a revised version of the previous Codex-strategy-search paper. It should describe the
current JSHS workspace as research software for reproducible daily A-share backtesting. The Codex authoring workflow is
an important user-facing route and an illustrative use case, but it is not the sole scientific contribution and it is
not used to make claims about agent superiority, developer productivity, or investment returns.

The working title is:

> **JSHS: A Point-in-Time-Safe and Execution-Aware Research Software Framework for Reproducible Daily A-Share Backtesting**

Two acceptable alternatives are:

- **JSHS: Reproducible Daily Backtesting with Explicit Data, Execution, and Artifact Contracts**
- **JSHS: A Panel-Native Research Software Architecture for Causal and Execution-Faithful A-Share Backtesting**

The first title is preferred because it names the software problem, the domain, and the two properties that can be
tested directly: point-in-time safety and execution semantics.

## 2. Current release boundary

The article must not cite the historical `softwarex-v1.0.0` snapshot as the evaluated implementation. That snapshot,
its DOI, its candidate traces, and its paper experiment reports remain historical evidence only.

The current checkout was inspected on 2026-10-22:

- branch: `codex/engineering-simplification-20261020`;
- HEAD: `bacec95b`;
- worktree: 111 modified tracked files and 10 untracked files;
- current execution-core refactor record: E00-E06 are recorded as complete, while E07-E08 still require the final
  consumer migration, integration, and release evidence;
- current architecture documentation explicitly states that old paper-experiment runners are not maintained in the
  current checkout;
- `data/panel_snapshots` does not yet contain a formal frozen publication input according to the current architecture
  record.

Therefore the current paper object is a planned release, not the present dirty worktree. The final article must bind
every result to one clean commit, one release tag, one public source archive, one data identity, and one dependency
environment.

## 3. Claim boundary

### Claims the paper may make after evidence is complete

- JSHS provides one typed execution path from an immutable request and prepared backtest to explicit decisions,
  account execution, results, diagnostics, and artifact publication.
- JSHS represents point-in-time data identity, availability, panel row identity, and OHLCV invariants as explicit
  contracts rather than relying on informal DataFrame conventions.
- JSHS supports multiple daily backtesting execution policies while preserving their distinct economic meanings.
- JSHS makes output generations immutable and auditable, so a result can be inspected and replayed by identity.
- On the declared fixtures and frozen workloads, the released implementation passes the reported correctness and
  performance tests.
- The software can be reused through offline fixtures without a database or vendor token, while authorized users can
  replay against an identified market panel.

### Claims the paper must not make

- that a development backtest demonstrates future profitability;
- that JSHS is superior to human researchers or to Codex generally;
- that the software is a secure sandbox for uploaded Python strategies;
- that historical results are independent trials or population-level estimates;
- that a same-host replay is independent reproduction;
- that a quick smoke test is a formal performance non-regression proof;
- that restricted market data are openly redistributable;
- that an old snapshot result transfers automatically to the current implementation.

## 4. Likely rejection risks and response strategy

No decision letter is currently present in the repository. The following are risk hypotheses, not claims about what the
previous reviewers actually wrote.

| Risk hypothesis | V2 response |
| --- | --- |
| The contribution looked like an LLM strategy-search report rather than reusable software | Make contracts, execution ownership, data identity, artifact generations, and reuse the main narrative; keep Codex as one route through the software |
| The reported software and the cited repository were not the same version | Freeze a new clean public candidate and bind the manuscript, tag, DOI, manifest, and release report to the same commit |
| The evidence mixed engineering tests, financial outcomes, and agent claims | Separate correctness, performance, reproducibility, and user workflow evidence into independent research questions |
| The market data boundary weakened reproducibility | Ship public synthetic/offline fixtures, document the exact authorized-data manifest, and label real-data replay as authorization-gated |
| Performance numbers lacked a matched protocol or an adequate baseline | Pre-register the workload, baseline, warm-up/repetition rule, memory measure, and comparison fields before collecting results |
| The system was too broad to evaluate clearly | Define one primary product surface: daily panel backtesting; treat factor research, Web catalog, and agent authoring as bounded secondary surfaces |
| The novelty was described as algorithmic despite being primarily engineering | State the contribution as an implemented research-software architecture and evaluate the contracts and workflow directly |

If a decision letter becomes available, map each reviewer point to this table before expanding the manuscript. Do not
invent a response to an unobserved comment.

## 5. Research questions and evidence

The paper should use software questions rather than strategy-performance questions.

| Question | Evidence required | Acceptance condition | Status |
| --- | --- | --- | --- |
| RQ1. Does the engine preserve financial and causal semantics across supported execution paths? | Hand-calculated fixtures, contract tests, prefix-causality mutations, six-engine/mode matrix, before/after financial oracle | No unexplained mismatch in declared keys, row order, OHLCV, signals, orders, fills, holdings, cash, NAV, or summary metrics | Stage evidence exists; final release-bound rerun pending |
| RQ2. Does the point-in-time and panel contract prevent common data-leakage and identity failures? | PIT schema tests, `available_at` checks, future-row perturbations, missing-next-bar cases, duplicate-key and manifest mutation tests | Invalid inputs fail closed; historical outputs remain unchanged under permitted future perturbations | Partly implemented; formal publication fixture pending |
| RQ3. Does the artifact protocol make results identifiable and repeatable? | Repeated process replays, clean exported-tree replay, generation manifest audit, schema-v2 reader/writer checks | Same normalized digest for deterministic fields; timing/path/run IDs excluded only by declared normalization | Existing product contracts; current-version replay pending |
| RQ4. Does the panel-native/runtime design improve resource use on declared workloads without changing results? | Matched naive baseline and current implementation, fixed panel identity, wall time, peak RSS, memory estimate, repetitions, confidence summary | Exact financial parity plus predeclared time/RSS budget or an honestly reported non-improvement | E06 diagnostic evidence exists; final benchmark and baseline decision pending |
| RQ5. Can a new user run and extend the software without proprietary agent state? | Offline smoke, author API example, scaffold/check/backtest example, public export audit, clean installation | A fresh environment completes the documented offline workflow and produces valid structured output | Product path exists; publication capsule pending |

The article should not add a sixth question about Codex productivity unless a new controlled experiment is designed,
approved, and completed. The current software is already publishable as research infrastructure without that claim.

## 6. Software story

The narrative should follow this order:

1. **Problem:** daily backtests are easy to run but difficult to trust when data availability, portfolio timing,
   market constraints, stateful execution, and output identity are implicit.
2. **Design response:** JSHS turns those assumptions into typed boundaries and a single prepared execution request.
3. **Execution:** a panel is normalized and sealed; a strategy plan emits aligned decisions; explicit engines execute
   orders and account phases; a `RunResult` projects financial and diagnostic artifacts.
4. **Verification:** causal, schema, financial, lifecycle, and artifact contracts are tested independently and in
   end-to-end combinations.
5. **Reuse:** the same contracts serve CLI, Web, Codex authoring, offline smoke, and authorized real-data studies.
6. **Limits:** the engine is a research backtester, not a broker simulator with full market microstructure and not a
   production trading or security sandbox.

The current implementation supports the following bounded surfaces:

- panel-native rule/factor strategies;
- explicit single-stock testing;
- six engine presets: `legacy`, `slot`, `slot_broker`, `broker`, `fixed_rebalance`, and `target_weight`;
- `curve`, `assess`, and `single` result modes within each preset's declared contract;
- point-in-time panel providers and versioned panel manifests;
- immutable schema-v2 result generations;
- Web strategy-library execution through the same session owner;
- Codex authoring commands for capability discovery, fields, scaffolding, checking, backtesting, and explicit
  validation.

## 7. Required experimental package

### 7.1 Correctness and causal safety

Build a public, synthetic fixture suite with known outcomes. Each fixture must isolate one property:

- date and stock-key ordering;
- rolling and shift warm-up behavior;
- future-row perturbation and prefix invariance;
- cross-sectional ranking without shrinking the ranking population;
- missing next bar, suspension, zero volume, and price-limit behavior;
- T+1 inventory and cash settlement;
- open/close phase ordering and same-day sell/buy constraints;
- rejected, partially filled, and risk-limited orders;
- target-weight intent versus actual fills and holdings;
- end-of-window marking and assessment projection;
- artifact staging, READY validation, activation, and abort behavior.

For every fixture, retain input, expected decision, expected execution ledger, expected NAV, and the normalized result
digest. Do not use a large historical backtest as the only correctness demonstration.

### 7.2 Engine matrix

Freeze a table containing each supported engine, decision source, execution phase, supported run modes, and evidence
tests. The manuscript should explain why the engines are not interchangeable and should show at least one example where
using the wrong engine would change the financial interpretation.

### 7.3 Performance

The performance experiment must be separated from correctness:

- freeze one or more panel identities and the exact stock/date ranges;
- define a small public fixture and a larger authorized or distributable benchmark input;
- compare the current path against a deliberately simple baseline with the same financial contract;
- distinguish preparation, panel normalization, decision computation, account execution, projection, and total time;
- report median and dispersion over repeated runs, peak process-tree RSS, and input/output sizes;
- record CPU, RAM, OS, Python, NumPy, pandas, Numba, and thread settings;
- publish the command, configuration, fixture manifest, raw machine-readable results, and plotting script.

The E06 200,000-row diagnostic is useful as a candidate result, but it cannot be copied into the paper until it is
rerun and bound to the final release identity.

### 7.4 Reproducibility

The release must contain:

- a clean exported public source tree;
- `CITATION.cff`, license, dependency lock/constraints, release notes, and a machine-readable manifest;
- public offline fixtures and a no-token smoke command;
- an authorized-data acquisition and verification document with schema, date range, row counts, and SHA-256;
- a normalized replay command that writes results outside the immutable release tree;
- raw JSON/CSV results and figure-generation code;
- a clear statement separating exact software replay from adaptive Codex regeneration and from independent replication.

## 8. Release gates

The current version becomes the paper version only after all gates below pass on the same source identity.

### Gate A: implementation closeout

- Finish E07 and E08 in `V1_EXECUTION_CORE_REFACTOR_PLAN_2026-10-20.md`.
- Resolve or explicitly classify remaining modified files and untracked files.
- Run the project-mandated changed-path verification.
- Run the full authoring gate when authoring/API/tool paths changed.
- Run full quality, coverage, type, Web, dependency, and release audits at the final commit.

### Gate B: financial and data evidence

- Re-run the frozen financial oracle against the final source.
- Freeze the panel/PIT/sidecar inputs and verify their identities.
- Run the causal, PIT, execution-state, and artifact mutation suites.
- Record all skipped or resource-limited tests as limitations, never as passes.

### Gate C: performance evidence

- Run the matched baseline protocol.
- Store raw machine-readable results outside the source tree during measurement.
- Bind the final report to source, input, configuration, and environment hashes.
- Do not retain any result that was measured before the final source freeze as a current-version result.

### Gate D: public capsule

- Export from a clean worktree using `tools/export_full_repo.py --clean`.
- Run `audit_full_public_surface.py` and `smoke_full_public_repo.py` from the exported tree.
- Inspect secrets, paths, licenses, dependencies, and data exclusions.
- Publish a version tag and archival DOI only after the final manuscript numbers are frozen.

### Gate E: manuscript consistency

- Every number in the manuscript has a source file and command.
- Every table and figure can be regenerated from the public capsule or is labeled as authorization-gated.
- Old SoftwareX snapshot identifiers are not presented as current results.
- The AI-use statement, author contributions, data rights, and security boundary are approved by the authors.

## 9. Manuscript structure and writing budget

The companion draft is `softwarex_current_v2_manuscript.md`.

| Section | Purpose | Target |
| --- | --- | ---: |
| Abstract | Software problem, design, verified evidence, limits | 180-220 words |
| 1. Motivation and significance | Why trustworthy daily backtesting is a software problem | 500-700 words |
| 2. Software description | Architecture, contracts, execution paths, artifacts | 1,500-2,000 words |
| 3. Illustrative examples | Offline run, strategy authoring, target-weight/account trace | 600-900 words |
| 4. Quality assurance | Correctness, causality, PIT, lifecycle, artifact evidence | 900-1,200 words |
| 5. Performance and reproducibility | Matched protocol, replay, resource results | 700-1,000 words |
| 6. Reuse and limitations | Data rights, security, market microstructure, scope | 500-700 words |
| 7. Conclusions | Reusable contribution and boundaries | 200-300 words |

The first draft intentionally leaves quantitative result fields marked `EVIDENCE REQUIRED`. Results must be inserted
only after Gate B-D, not inferred from current test count or historical reports.

## 10. Figures and tables

Recommended core figures:

1. System boundary and main execution flow: request -> preparation -> sealed panel -> decision -> account phases ->
   `RunResult` -> immutable generation.
2. Point-in-time and causal data flow: raw sources, availability time, PIT provider, panel identity, strategy view,
   and prefix-causality check.
3. Account-phase state diagram for signal, broker, fixed-rebalance, and target-weight paths.
4. Artifact publication protocol: staging, validation, READY, atomic activation, and abort.
5. Performance plot with matched workloads and error bars, generated from raw JSON.

Recommended core tables:

1. Execution-engine matrix and economic meaning.
2. Contract/failure class matrix and test evidence.
3. Reproducibility capsule contents and data-access boundary.
4. Performance protocol and environment.
5. Final measured results, with source/input/report identifiers.

Do not include a strategy-equity-curve figure as the central contribution. It may appear as a small illustrative
example, explicitly labeled as a backtest demonstration rather than investment evidence.

## 11. Immediate next work

1. Obtain and archive the previous decision letter if available; map actual reviewer points without changing the
   current claim boundary.
2. Finish and verify the execution-core refactor through E08.
3. Create a paper protocol file for RQ1-RQ5 before collecting new results.
4. Freeze public synthetic fixtures and the authorized-data identity.
5. Run the final correctness and performance package on a clean release candidate.
6. Replace the evidence placeholders in `softwarex_current_v2_manuscript.md` and generate figures/tables.
7. Perform an author/legal/data review, then tag and archive the exact release.

Until step 5 is complete, the manuscript is a controlled draft, not a submission-ready paper.
