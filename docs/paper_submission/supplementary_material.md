# Supplementary Material: JSHS Iterative Engineering System

This supplement provides the detailed protocols and evidence behind the manuscript, “JSHS: A Codex-Operated Iterative Engineering System for Rule-Based Strategy Development.” JSHS evaluates deterministic rule modules; no fitted return predictor contributes to the reported strategy.

## S1. Evidence hierarchy

Four evidence layers are kept separate.

1. The original longitudinal case records one real, open-budget Codex-operated development process. It is an existence and process-audit case.
2. Replay, execution sensitivity, modeled faults, parity, and command latency verify the evaluator that supports iteration.
3. Release and data manifests define what another party can reuse or rerun. They do not turn same-host repeatability into independent reproduction.
4. A short-budget feedback-format experiment is retained only as an excluded infrastructure-failure audit; it contributes no effectiveness result.

Supported claims are limited to the observed artifacts and declared settings. Excluded claims include future profitability, out-of-sample validity, a population success rate, an expected number of search iterations, human-productivity superiority, provider-independent Codex behavior, cross-framework speed superiority, and independent third-party reproducibility.

## S2. Artifact identities

| Artifact | SHA-256 | Role |
| --- | --- | --- |
| Longitudinal protocol | `b0d9adf9e43bd610afcb85c4fed7c58c0c26b59683ef50d103e116d5c0f3d2fe` | Frozen before original search |
| Complete 22-round trace | `f6c8f7760d2c2328511bac32e48bce683d0ff12a8d9877d754e8a0d920c8f7c6` | Original adaptive case |
| Final rule source | `c8458d33913e553cc54a1930a6606172cd443c5f294ae496d14342bb7ace62f3` | First-passage candidate |
| Workflow-comparison base protocol | `8b4b50ad5a14f24ecb65089e1457c7e8bfd7c7c2f63ff8ec8a683e4b40c179ce` | Excluded short-budget feedback experiment |
| Preformal order amendment | `e817dd30a03a0780e3e892c5adcf3afd4480fed7db17b150a506279ebde5e56f` | Excluded counterbalancing amendment |
| Workflow pilot report | `5a65b307a03e35e6949ad3c1a0258aee1a4e5ebbefca68b2a2e7620cc1f24bf5` | Calibration only; not a result |
| Exclusion record | `tools/paper_experiments/workflow_comparison_exclusion_20260813.json` | 184/192 generation calls failed; no result included |
| Excluded formal report | `c6892763ab5e08fffe50f698425159271ae2426370f0b764b581718b4f70f19a` | Raw audit material; post-run audit supersedes reported validity |
| Replay/performance protocol v2 | `27e8ca50c20903cdb8ac1b9876d223dfe5617bfb3e1afe861ecb0c3cfe0b2dff` | Same-workspace replay and internal pairs |
| Same-workspace replay report | `7c686796e2cfa42134725b1e1d91372c7d535b614f58210efbc2319e07f09e0a` | Three exact replays |
| Clean-snapshot protocol v2 | `7158be2f7b43f5ecdd071c204e4e495d9479f0a216cd3b37c9c0b02afbdd86d0` | Clean-source same-host replay |
| Clean-snapshot report v2 | `4da44a597816cb2570273a20891206c1ff8e9a199629be38f0b46e64df353b6e` | Exact clean-source result |
| Trading-sensitivity report | `8472910b3a3ddcdaa72a57e80dda32fac28dea944e0ad1a159fdbd55b0271bbb` | Exit timing and sell-tax variants |
| Contract protocol | `2ce3c6bf56dd4cd99fc49687ff5ac1b89a29d9224124f525dd8c92c9abaee8e2` | Modeled fault benchmark |
| Contract report | `76b8d75c46e6bb221ab4d7d63f26ebe6f6ea15e5e6c78f695eca0532f8cef2c9` | 108 faults and 54 controls |
| Internal performance report | `838372eef6abd9d4cfc7fa8851cc7e69b52262940b98446b0860d5a127de7213` | 140 exact-output pairs |
| Scaling protocol | `91d109ae4773fe3d26b54571ab6665f13243b7b682e1da5955eb633887927584` | Real-command measurement |
| Scaling report | `f0d1590493567f5b1eae2ef3161d841ae1a1452610ead99a0e2dc7b83d42862e` | 12 isolated command runs |
| Market panel | `204857163855950700f53b8e84a4dbdd4edad7ad052ff6f21e0ce0bdbca9b83e` | Licensed Parquet input |
| Panel manifest | `e9d8b6772d3977eaba653569b86e23c3ca5408eab5ccca4dd9210d0a27f5b4fe` | Data identity and schema |

The original search ran in a dirty worktree at commit `e1e1207109f9200451cf84f96cbd979a0adad92f`; that commit is not a complete experiment identity. The clean-source replay exported commit `32853ad1b383aff927ab5335473770a9aefb3dce`, tree `e59a9e46584d951862710575678ab6fa4dfa63a7`, then added only declared hash-bound overlays and the licensed panel.

## S3. System workflow and evaluator states

### S3.1 User-facing sequence

The recommended sequence is:

1. Freeze dates, universe, execution, costs, portfolio, and strict historical objectives.
2. Create or revise one deterministic strategy module.
3. Run `python tools/codex_strategy.py backtest ...`.
4. Read `summary.json` first; inspect detailed artifacts only as needed.
5. Repair `Invalid`, revise `Unmet`, and stop at the first `Passed` result.
6. Preserve source identity and complete evidence for every attempt.

The canonical command surface is `capabilities`, `fields`, `scaffold`, `check`, `backtest`, and `validate`. Normal development uses `backtest`; `validate` is an explicit promotion/sealed-validation action.

### S3.2 State semantics

| State | Valid backtest? | All objectives pass? | Permitted interpretation | Next action |
| --- | --- | --- | --- | --- |
| `Invalid` | No | Not evaluated | Implementation or run failure only | Repair the failed stage |
| `Unmet` | Yes | No | Financial metrics are usable under the contract | Revise the rule or hypothesis |
| `Passed` | Yes | Yes | First-passage historical result | Stop and preserve evidence |

The original development protocol has no maximum iteration count or search wall time. A worker timeout isolates one infrastructure fault; it is not a search budget. A user cancellation or infrastructure failure is not relabeled `Passed`.

### S3.3 Original and excluded-experiment visibility

The original 22-candidate case ran in a continuing local Codex chat. Codex could inspect repository files and retained artifacts; only reading a pre-existing successful strategy source was prohibited. The exact service model, revision, seed, reasoning effort, and token use were not exposed.

The excluded comparison attempted a narrower interface: each generation call started in a fresh empty read-only workspace with user configuration ignored. Its prompt contained the same objective, current source, and arm-specific feedback. This boundary was useful for diagnosing the experiment, but the experiment did not produce analyzable paired outcomes.

## S4. Original longitudinal case

### S4.1 Frozen request and measurement contract

The verbatim request was:

```text
2021-2025，科创板、创业板，累计收益>500%，最大回撤<30%，胜率>55%
```

Machine thresholds were `cum_return > 5.0`, `max_drawdown < 0.30`, and `actual_segment_win_rate > 0.55`. The initial source was `strategies/templates/iterative_template.py`, SHA-256 `f46d0e3bfd5fe7c46dacc79b072140e256797e980ed90e069300e260d429e648`. One generated source file was mutable. No iteration or search-time maximum was imposed; a 3,600-second worker timeout isolated infrastructure faults only.

The evaluation window was 2021-01-01 through 2025-12-31 with 250 prior trading days of context. The initial capital was CNY 1,000,000; six equal slots were arranged 3 x 2 with round-robin assignment, fill-all re-entry, and mark-to-market window closure. The panel manifest declares 16,723,839 rows, 5,530 securities, 1990-12-19 through 2026-07-22, and no duplicate `(trade_date, stock_code)` keys.

The original universe came from a freeze-date master filtered to codes beginning 300, 301, or 688, excluding Beijing and ST securities. The later comparison pins the original 1,956-code list because the live master subsequently added `688646.SH`. The fixed list SHA-256 is `6c5c352b7788fd8a30ef4dc5ad18268dac3d7e9a3cbe957f85aee1b8eacb13c7`.

Signals were available after close; purchases executed at the following open; exits used the official close under the after-hours fixed-price interpretation; T+1, no-trade-day and price-limit filters, tradability precheck, and required next bars were enabled. Costs were 3 basis points commission per side, CNY 5 minimum commission, 5 basis points sell stamp duty, and 5 basis points slippage.

### S4.2 Complete trace

| Iteration | State | Return (%) | Drawdown (%) | Win rate (%) | Wall time (s) | Source prefix |
| ---: | --- | ---: | ---: | ---: | ---: | --- |
| 1 | Unmet | 20.25 | 58.67 | 32.81 | 27.29 | c27736b1 |
| 2 | Unmet | 75.59 | 16.61 | 46.15 | 20.83 | cfdb3749 |
| 3 | Unmet | 17.53 | 22.65 | 27.92 | 19.54 | 95845031 |
| 4 | Unmet | -7.96 | 12.00 | 33.33 | 16.93 | 438dd067 |
| 5 | Unmet | 14.41 | 19.96 | 62.31 | 18.99 | 14836bbb |
| 6 | Unmet | 124.26 | 23.81 | 39.34 | 16.30 | 5f3473c7 |
| 7 | Unmet | 92.75 | 22.73 | 44.00 | 18.60 | fbb5f855 |
| 8 | Unmet | 78.22 | 18.64 | 57.78 | 19.88 | fdea3eae |
| 9 | Unmet | 85.42 | 13.00 | 54.90 | 27.48 | e37ab7b7 |
| 10 | Unmet | 221.81 | 13.53 | 62.41 | 21.63 | 9ed85883 |
| 11 | Unmet | 198.50 | 35.27 | 68.81 | 19.50 | 9cd8a74a |
| 12 | Unmet | 220.88 | 12.61 | 70.09 | 22.68 | 0f8d4996 |
| 13 | Unmet | 203.37 | 42.52 | 41.86 | 21.61 | ad8ea2a6 |
| 14 | Unmet | 195.85 | 11.36 | 68.70 | 20.66 | 56cb348e |
| 15 | Unmet | 221.11 | 12.52 | 68.57 | 23.66 | eb42ed09 |
| 16 | Unmet | 450.70 | 7.82 | 61.88 | 40.11 | 4b4bedcf |
| 17 | Unmet | 329.19 | 14.22 | 59.80 | 24.34 | 0786223b |
| 18 | Unmet | 341.38 | 17.30 | 68.18 | 36.83 | 260c3ccf |
| 19 | Unmet | 226.93 | 17.27 | 56.98 | 33.67 | d5a3dfec |
| 20 | Unmet | 435.48 | 9.63 | 65.19 | 25.31 | 19ac594a |
| 21 | Unmet | 391.41 | 12.44 | 65.12 | 26.96 | 9c145b63 |
| 22 | Passed | 506.00 | 7.45 | 65.19 | 102.11 | c8458d33 |

All runs were contract-valid. The observed elapsed time was 20,093.782 seconds; recorded backtest wall time totaled 604.916 seconds. The remainder includes interaction, inspection, reasoning, source editing, and artifact analysis and is not a controlled productivity measure.

### S4.3 Final rule module

The final strategy uses deterministic lagged returns, rolling moving averages, prior highs/lows, volatility, volume, close-location, breakout, and cross-sectional breadth features. It contains no model fit, predictor call, serialized estimator, tree ensemble, or neural network. Its historical narrative is not evidence of expected future return.

## S5. Excluded short-budget feedback experiment

### S5.1 Intended question and design

The exploratory question was whether explicit `Invalid`/`Unmet`/`Passed` feedback would change short-run candidate generation relative to ordinary metric feedback. The design used four prespecified source rounds (5, 11, 16, and 21), three repetitions, two arms, and a maximum of eight generated candidates or 1,800 seconds per session. Arm order was counterbalanced before the formal run. This was an artificial observation window for a feedback-format ablation; it was never a substitute for JSHS's open-ended first-passage workflow and cannot estimate strategy rarity, success probability, or developer productivity.

### S5.2 Post-run audit and exclusion

The raw directory contains 24 sessions and 192 attempted generation iterations. Only the first JSHS session produced eight candidate modules. The remaining 184 Codex CLI calls exited with return code 1 and produced no candidate source. Consequently, zero sessions provide a usable comparison outcome. The original runner incorrectly continued those calls as parser-level `Invalid` candidates and wrote a `valid` report; the post-run audit supersedes that flag. The exclusion record is `tools/paper_experiments/workflow_comparison_exclusion_20260813.json`, and its report SHA-256 is `c6892763ab5e08fffe50f698425159271ae2426370f0b764b581718b4f70f19a`.

The experiment is excluded from all manuscript tables, figures, effect claims, and efficiency claims. It is retained to demonstrate why external-generation failures must be classified as infrastructure failures rather than as strategy-invalidity evidence. The corrected runner stops a session at the first generator failure and marks the report invalid; the integration and figure builders reject such reports.

### S5.3 Calibration pilot

The one-task pilot used round 13 and two iterations per arm. Neither arm passed and all four generated candidates were valid. It is calibration evidence only and is not pooled with the excluded formal run or the real 22-candidate case.

## S6. Execution and cost sensitivity

| Variant | Sell timing | Fixed sell tax | Return (%) | Drawdown (%) | Win rate (%) | Result |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Baseline | Official close | 5 bp | 506.00 | 7.45 | 65.19 | Passed |
| Timing sensitivity | Following open | 5 bp | 308.61 | 12.69 | 58.72 | Return unmet |
| Cost bound | Official close | 10 bp | 496.94 | 7.48 | 65.19 | Return unmet |
| Combined | Following open | 10 bp | 302.64 | 12.80 | 58.72 | Return unmet |

The official-close variant assumes participation after the close in the growth boards' fixed-price mechanism. It does not use a following bar, but it assumes that the order is eligible and filled at the closing price. After-hours depth, queue priority, partial fills, and capacity are not modeled. Following-open exits are the stricter timing alternative.

The engine accepts one fixed sell stamp-duty rate per run. China reduced the rate from 10 to 5 basis points on 2023-08-28. The 10-basis-point variant is therefore a conservative whole-window bound, not an exact historical date-segmented tax replay.

## S7. Repeatability and reproducibility

### S7.1 Same-workspace replay

Three fresh Python processes and output directories produced one normalized digest:

```text
8d170abce8fae6cde833d2217e0bcf16b18d965d5c96dc79638c123e79716981
```

| Repeat | Wall time (s) | Peak process-tree RSS (GiB) | Digest |
| ---: | ---: | ---: | --- |
| 1 | 26.879 | 5.716 | Exact |
| 2 | 21.327 | 6.554 | Exact |
| 3 | 25.002 | 6.616 | Exact |

Validation v1 had compared path-derived hashes and was corrected before v2: distinct output directories changed compiled/configuration hashes while financial, source, universe, objective, and stage evidence was identical. V2 consistently excludes paths, timestamps, run IDs, timing, RSS, and path-derived hashes.

### S7.2 Clean-source same-host replay

The first clean-snapshot attempt omitted `stock_daily.manifest.json` and failed. It is retained at `output/paper_experiments/clean_snapshot_replay_20260813` as failed audit evidence. V2 included the manifest and succeeded from a `git archive` export with no `.git` directory. The final source, worker/protocol, original-universe summary, panel, and manifest were copied or hard-linked only after SHA-256 verification. The normalized digest matched exactly.

This replay used the same physical host, Python executable, dependencies, and licensed local market data. It is clean-source same-host repeatability, not independent reproduction.

### S7.3 Reproducibility matrix

| Component | Current status | Requirement or limitation |
| --- | --- | --- |
| Final strategy evaluation | Reproducible on same host | Exact digest in three workspace runs and clean source export |
| Final evaluation with real data | Reproducible for authorized users in principle | Exact panel and manifest required; independent party not yet tested |
| Contract fault benchmark | Reproducible without vendor data | Synthetic, frozen mutations and controls |
| Internal performance pairs | Reproducible without vendor data | Synthetic inputs; host-dependent timing |
| Real-command scaling | Reproducible with authorized data | Absolute time/RSS depend on host and cache state |
| Original 22-step Codex search | Not exactly reproducible | Service revision, seed, hidden state, and continuing conversation unavailable |
| Excluded short-budget comparison | Not a result | External generation failures; no analyzable paired outcomes |
| Independent third-party reproduction | Not yet established | Requires separate party, environment, release snapshot, and authorized data |

## S8. Modeled contract benchmark

Nine families contained 12 developer-designed faults and six clean controls each. All 162 samples completed.

| Family | Faults detected | Controls accepted |
| --- | ---: | ---: |
| Future-data syntax | 12/12 | 6/6 |
| Centered rolling syntax | 12/12 | 6/6 |
| Signal ownership syntax | 12/12 | 6/6 |
| Prefix causality | 12/12 | 6/6 |
| Input-order invariance | 12/12 | 6/6 |
| Panel keys and order | 12/12 | 6/6 |
| Column alignment and dtype | 12/12 | 6/6 |
| Column ownership and aliasing | 12/12 | 6/6 |
| Tradability and next bar | 12/12 | 6/6 |

Treatment sensitivity was 1.000 (Wilson 95% interval 0.9657-1.0000) and specificity 1.000 (0.9336-1.0000). These faults were authored by the developers and are not a sample of naturally occurring Codex errors. The families do not exhaust real-world risk. Dynamically constructed future access, malicious code, credential access, network abuse, and arbitrary external-resource use require separate security analysis.

## S9. Evaluator parity and operational performance

### S9.1 Internal exact-output pairs

Synthetic panels use seed 20260812. Each of seven cases has 20 paired reference/panel-native measurements after warm-up and calibration. Ratios are panel-native/reference; 10,000 paired bootstrap samples form the reported 95% intervals. Every pair had equal canonical output before timing was interpreted.

| Case | Rows | Wall ratio (95% interval) | CPU ratio | RSS ratio | Exact pairs |
| --- | ---: | --- | ---: | ---: | ---: |
| K6 end-to-end selection | 258,048 | 1.125 (1.078-1.169) | 1.117 | 0.989 | 20/20 |
| K7 end-to-end selection | 774,144 | 1.225 (1.196-1.255) | 1.233 | 0.954 | 20/20 |
| K1 index | 258,048 | 1.383 (1.343-1.423) | 1.373 | 1.107 | 20/20 |
| K2 index | 774,144 | 1.471 (1.451-1.492) | 1.474 | 1.173 | 20/20 |
| K3 selection kernel | 258,048 | 0.432 (0.424-0.440) | 0.434 | 1.132 | 20/20 |
| K4 selection kernel | 774,144 | 0.411 (0.403-0.421) | 0.408 | 1.262 | 20/20 |
| K5 quote access | 774,144 | 1.014 (0.988-1.040) | 1.019 | 1.361 | 20/20 |

The operation-level conclusion begins with K6/K7: complete panel-native selection was 12.5%-22.5% slower. K3/K4 show that the selection kernel itself was faster, but index construction and quote access offset the gain. Panel-native execution is not a universal speedup.

### S9.2 Actual command scaling

The final rule source, fixed universe, costs, six-slot portfolio, and 250-day context were held constant. Each run launched a new parent and protected worker. OS file cache was not flushed; window order varied.

| Window | Target rows | Context rows | Wall median (range), s | RSS median, GiB | Target rows/s |
| --- | ---: | ---: | --- | ---: | ---: |
| 2025 | 461,540 | 1,178,889 | 16.25 (14.91-17.70) | 3.48 | 28,410 |
| 2024-2025 | 908,569 | 1,598,367 | 17.52 (15.76-17.80) | 4.59 | 51,861 |
| 2023-2025 | 1,329,479 | 1,961,950 | 17.66 (17.17-23.48) | 5.62 | 75,269 |
| 2021-2025 | 1,985,663 | 2,460,733 | 23.87 (21.59-25.34) | 6.58 | 83,189 |

Throughput rises because fixed process, loading, and context costs are amortized over more target rows. It is not evidence that the engine accelerates as the window grows. Figure S1 plots scaling; Figure S2 plots all internal ratios.

## S10. Reproduction commands

Run from the repository root. Use new output directories and obtain the licensed panel legally.

### S10.1 Verify primary identities

```powershell
Get-FileHash -Algorithm SHA256 tools/paper_experiments/protocol_longitudinal_search_20260812.json
Get-FileHash -Algorithm SHA256 strategy_library/generated/codex_paper_2021_2025_target_search.py
Get-FileHash -Algorithm SHA256 data/panel_cache/stock_daily.parquet
Get-FileHash -Algorithm SHA256 data/panel_cache/stock_daily.manifest.json
```

### S10.2 Replay final evaluation

```powershell
python -m tools.paper_experiments.final_strategy_replay `
  --protocol tools/paper_experiments/protocol_codex_system_validation_v2_20260812.json `
  --output-dir output/paper_experiments/reproduction/final_strategy_replay_v2
```

### S10.3 Run clean-source same-host replay

```powershell
python -m tools.paper_experiments.clean_snapshot_replay `
  --protocol tools/paper_experiments/protocol_clean_snapshot_replay_v2_20260813.json `
  --output-dir output/paper_experiments/reproduction/clean_snapshot_replay_v2
```

### S10.4 Rerun supporting evaluator experiments

```powershell
python tools/run_paper_experiments.py contracts `
  --protocol tools/paper_experiments/protocol_contract_benchmark_20260812.json `
  --output-dir output/paper_experiments/reproduction/contracts

python tools/run_paper_experiments.py performance `
  --protocol tools/paper_experiments/protocol_codex_system_validation_v2_20260812.json `
  --output-dir output/paper_experiments/reproduction/performance

python -m tools.paper_experiments.real_workflow_scaling `
  --protocol tools/paper_experiments/protocol_real_workflow_scaling_20260812.json `
  --output-dir output/paper_experiments/reproduction/scaling
```

### S10.5 Audit the excluded feedback experiment

The raw directory is retained for audit only. Do not pool or integrate its report.

```powershell
Get-FileHash -Algorithm SHA256 output/paper_experiments/workflow_comparison_formal_included_20260813/report.json
Get-Content -Raw tools/paper_experiments/workflow_comparison_exclusion_20260813.json
```

The corrected runner can be syntax-checked and tested without calling the external provider:

```powershell
python -m py_compile tools/paper_experiments/workflow_comparison.py
python -m pytest tests/test_paper_experiments.py -q
```

### S10.6 Rebuild figures and manuscript

```powershell
python -m tools.paper_experiments.render_submission_figures `
  --performance-report output/paper_experiments/codex_system_validation_20260812/performance_v2/report.json `
  --search-trace output/paper_experiments/codex_longitudinal_search_20260812/trace.json `
  --scaling-report output/paper_experiments/codex_system_validation_20260812/real_workflow_scaling/report.json `
  --output-dir docs/paper_submission/figures

python -m tools.paper_experiments.build_submission_docx `
  --source docs/paper_submission/softwarex_manuscript.md `
  --output docs/paper_submission/jshs_softwarex_manuscript.docx
```

## S11. Research snapshot and data boundary

The current alpha wheel is not the evaluated system. The paper release must include the complete evaluated V1 source surface needed by the canonical command, the paper experiment tools and protocols, the final strategy, non-sensitive reports, figures and figure code, focused tests, environment/dependency metadata, and a file manifest. It must exclude credentials, private strategies, host-local paths, vendor-restricted data, and unrelated V2/V3 or Web runtime artifacts.

The market panel can remain external. The release should provide schema, date and row ranges, acquisition/licensing instructions, manifest SHA-256, panel SHA-256, and a synthetic smoke fixture. A release tag and DOI must identify the reviewed research snapshot, not the smaller `src/jshs` package.

## S12. Primary evidence locations

- Original protocol and trace: `tools/paper_experiments/protocol_longitudinal_search_20260812.json`, `output/paper_experiments/codex_longitudinal_search_20260812/trace.json`
- Excluded feedback audit: `tools/paper_experiments/workflow_comparison_exclusion_20260813.json`, `output/paper_experiments/workflow_comparison_formal_included_20260813/report.json`
- Final source: `strategy_library/generated/codex_paper_2021_2025_target_search.py`
- Replay: `output/paper_experiments/codex_system_validation_20260812/final_strategy_replay_v2/report.json`
- Clean-source replay: `output/paper_experiments/clean_snapshot_replay_v2_20260813/report.json`
- Sensitivity: `output/paper_experiments/trading_sensitivity_20260813/report.json`
- Contracts, parity, scaling: `output/paper_experiments/codex_system_validation_20260812/`

## S13. Interpretation cautions

- Historical threshold satisfaction is not future prediction or investment advice.
- One adaptive trace does not estimate strategy rarity, success probability, or expected iterations.
- The final rule is heavily adapted to one interval and lacks holdout or live validation.
- The universe is a freeze-date snapshot, not point-in-time historical membership.
- The close-exit assumption depends on after-hours fill availability that is not modeled.
- The original Codex trajectory is not exactly reproducible; the excluded short-budget comparison is not an effectiveness result.
- Same-host replay is not independent reproduction.
- Modeled faults are developer-designed and do not exhaust security or correctness risks.
- Internal references are not external framework comparisons.
- Absolute latency and memory are one-host descriptive measurements.
- Author identity, policy declarations, a reviewed public snapshot, release tag, DOI, and data-license review remain required before upload.
