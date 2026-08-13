# Supplementary Material: JSHS Codex-Driven Rule-Strategy Search and Validation

This supplement records the evidence behind the SoftwareX manuscript, "JSHS: A Codex-Driven System for Auditable Rule-Strategy Search and Backtesting." It is intentionally limited to deterministic rule strategies and the repository's dedicated backtesting engine. No decision tree, boosting model, neural network, fitted scorer, or return predictor contributes to the reported strategy.

## S1. Evidence hierarchy and claim boundary

The study contains three evidence layers that must not be conflated.

1. **Pre-search first-passage protocol.** This protocol was frozen before Codex began modifying the paper strategy. It fixes the user request, initial template identity, one mutable strategy file, dates, universe, data, execution, costs, objectives, evidence retention, and first-passage stopping rule. It imposes no maximum iteration count or search wall time.
2. **Post-discovery validation.** After iteration 22 first passed, separate protocols froze the final source for exact replay, internal equivalence/performance, contract-fault evaluation, and real-command scaling. These protocols validate the software evidence but are not preregistrations of the completed search.
3. **Descriptive artifacts.** The 22 adaptive iterations, elapsed development time, absolute runtime, and memory use describe one observed Codex session and one host. They do not estimate a population success rate or expected future performance.

Supported claims are restricted to: one Codex-driven rule-strategy search reached the frozen historical criteria after 22 valid iterations; the final result replayed exactly under the same contract; the declared contracts detected the frozen modeled faults; internal reference and panel-native implementations produced identical canonical outputs in the declared workloads; and workload-specific runtime/memory values were observed.

Excluded claims include future-return prediction, out-of-sample profitability, a general Codex success probability, an estimate of the prevalence of qualified strategies, a causal effect of Codex financial knowledge, model superiority, and cross-framework performance superiority.

## S2. Frozen artifact identities

| Artifact | SHA-256 | Role |
| --- | --- | --- |
| Pre-search protocol | `b0d9adf9e43bd610afcb85c4fed7c58c0c26b59683ef50d103e116d5c0f3d2fe` | Frozen before strategy search |
| Frozen protocol copy | `b0d9adf9e43bd610afcb85c4fed7c58c0c26b59683ef50d103e116d5c0f3d2fe` | Evidence-directory copy |
| Complete search trace | `f6c8f7760d2c2328511bac32e48bce683d0ff12a8d9877d754e8a0d920c8f7c6` | All 22 adaptive iterations |
| First-passage record | `59aa82c027d39c582585ed8eba594d2768fc6ace2c6539b10b6a4166cb916b88` | Iteration 22 record |
| Final rule-strategy source | `c8458d33913e553cc54a1930a6606172cd443c5f294ae496d14342bb7ace62f3` | Frozen after first pass |
| Validation protocol v2 | `27e8ca50c20903cdb8ac1b9876d223dfe5617bfb3e1afe861ecb0c3cfe0b2dff` | Replay and internal performance |
| Final replay report | `7c686796e2cfa42134725b1e1d91372c7d535b614f58210efbc2319e07f09e0a` | Three isolated replays |
| Scaling protocol | `91d109ae4773fe3d26b54571ab6665f13243b7b682e1da5955eb633887927584` | Post-discovery real-command measurement |
| Scaling report | `f0d1590493567f5b1eae2ef3161d841ae1a1452610ead99a0e2dc7b83d42862e` | 12 isolated process-tree runs |
| Contract protocol | `2ce3c6bf56dd4cd99fc49687ff5ac1b89a29d9224124f525dd8c92c9abaee8e2` | Post-discovery modeled-fault protocol |
| Contract report | `76b8d75c46e6bb221ab4d7d63f26ebe6f6ea15e5e6c78f695eca0532f8cef2c9` | 162 modeled samples |
| Performance report | `838372eef6abd9d4cfc7fa8851cc7e69b52262940b98446b0860d5a127de7213` | 140 paired measurements |
| Market panel | `204857163855950700f53b8e84a4dbdd4edad7ad052ff6f21e0ce0bdbca9b83e` | Local Parquet measurement input |
| Panel manifest | `e9d8b6772d3977eaba653569b86e23c3ca5408eab5ccca4dd9210d0a27f5b4fe` | Panel metadata |

The repository commit visible during the experiments was `e1e1207109f9200451cf84f96cbd979a0adad92f`. The worktree was dirty. Therefore, the commit by itself is not used as the complete experiment identity; the file-level hashes above are authoritative. A reviewed public release and archival DOI remain author actions required before submission.

## S3. First-passage search protocol

### S3.1 Verbatim objective

The frozen user request was:

```text
2021-2025，科创板、创业板，累计收益>500%，最大回撤<30%，胜率>55%
```

The corresponding machine thresholds were `cum_return > 5.0`, `max_drawdown < 0.30`, and `actual_segment_win_rate > 0.55`. These were strict inequalities.

### S3.2 Search rules

- Initial source: `strategies/templates/iterative_template.py`.
- Initial source SHA-256: `f46d0e3bfd5fe7c46dacc79b072140e256797e980ed90e069300e260d429e648`.
- Mutable module: `strategy_library.generated.codex_paper_2021_2025_target_search`.
- Only one strategy file could be modified.
- Pre-existing successful strategy source could not be read.
- Maximum iterations: none.
- Maximum search wall time: none.
- Per-run worker timeout: 3,600 s, used only for infrastructure fault isolation.
- Stop rule: stop source modification immediately after the first valid run satisfying all three objectives.
- Evidence rule: retain every `Invalid`, `Unmet`, and `Passed` record chronologically.

The search was adaptive: Codex read the prior valid result and artifacts, formed a source-level revision, reran the same command, and continued. Iterations are therefore dependent observations.

### S3.3 Data and universe

The panel manifest declares 16,723,839 rows, 5,530 stocks, dates from 1990-12-19 to 2026-07-22, and columns `trade_date`, `stock_code`, `open`, `high`, `low`, `close`, `volume`, and `amount`. Duplicate `(trade_date, stock_code)` keys were zero. Prices were source-native; the study did not independently reconstruct corporate actions.

The experiment used a freeze-date security master filtered by prefixes 300, 301, and 688, excluding Beijing and ST securities. The final frozen universe contained 1,956 codes with identity `6c5c352b7788fd8a30ef4dc5ad18268dac3d7e9a3cbe957f85aee1b8eacb13c7`. This is not historical point-in-time membership and therefore does not eliminate survivorship or listing-status bias.

### S3.4 Execution and costs

The evaluation window was 2021-01-01 through 2025-12-31, with a 250-trading-day context offset. The portfolio used CNY 1,000,000 initial capital, six equal-weight slots arranged 3 x 2, fill-all re-entry, round-robin slot assignment, and mark-to-market force close. Signals were available after close; buys occurred at next open; sells followed the signal-close convention with the declared T+1 shift. Intraday execution was disabled. Tradability precheck, no-trade-day filtering, price-limit filtering, and required next bars were enabled.

Transaction costs were enabled: 0.03% commission on purchases and sales, CNY 5 minimum commission, 0.05% sell stamp duty, and 5 basis points slippage.

## S4. Complete adaptive trajectory

The trace contains 22 records: zero `Invalid`, 21 `Unmet`, and one `Passed`. The full result table is reproduced in the main manuscript. The table below adds command wall time and makes the non-monotonic path explicit.

| Iteration | Class | Return (%) | Drawdown (%) | Win rate (%) | Wall time (s) | Source prefix |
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

Observed elapsed time was 20,093.782 s, of which 604.916 s was recorded backtest wall time. The difference includes Codex inspection, reasoning, source editing, artifact analysis, and interaction overhead. It is not a controlled measure of model latency or researcher productivity.

## S5. Final strategy semantics and non-model audit

The final source contains 444 lines. It is a deterministic panel rule strategy. It computes lagged one-, five-, 20-, 60-, and 120-session returns; rolling moving averages, prior highs and lows, volume ratios, volatility, close location, breakout ratios, and market breadth aggregates. Entry decisions combine explicit trend-quality, breakout, breadth, and reversal conditions. Exit decisions are Boolean rules over observable price/feature state and holding duration. Candidate ranking is a deterministic composite of declared features.

The source contains no import or invocation of scikit-learn, XGBoost, LightGBM, CatBoost, a decision tree, random forest, neural network, model `fit`, model `predict`, pickle/joblib loading, or UBJ model loading. `STRATEGY_SEMANTICS` declares `strategy_type: rule`, and the frozen validation protocol records `rule_only: true` and `fitted_model: false`.

The strategy narrative is not itself evidence of profitability. The evidence is the contract-valid historical execution under the declared data and accounting rules.

## S6. Exact replay

Validation v1 incorrectly compared two derived hashes that include the unique output directory. All financial, source, strategy-spec, universe, objective, and stage fields were identical, but those path-dependent hashes differed. Validation v2 was frozen after this audit and excludes them consistently with the predeclared removal of absolute paths.

Three v2 replays started new Python processes and used distinct output directories. Every normalized payload matched both the first-passage record and each other:

```text
8d170abce8fae6cde833d2217e0bcf16b18d965d5c96dc79638c123e79716981
```

| Repeat | Wall time (s) | Peak process-tree RSS (GiB) | Digest match |
| ---: | ---: | ---: | --- |
| 1 | 26.879 | 5.716 | Exact |
| 2 | 21.327 | 6.554 | Exact |
| 3 | 25.002 | 6.616 | Exact |

The normalized payload binds run completion, objective state, metrics excluding duration/timing, source and strategy-spec hashes, universe count/hash, contract status, and compile/framework/precheck/security/static-diagnostic stages. It excludes timestamps, paths, run identifiers, timing, RSS, and output-path-derived hashes.

## S7. Contract fault benchmark

The post-discovery contract protocol contains nine families, 12 modeled faults per family, and six clean controls per family. All 162 samples completed.

| Family | Faults detected | Clean controls accepted | Treatment false results |
| --- | ---: | ---: | ---: |
| Future-data AST | 12/12 | 6/6 | 0 |
| Centered-rolling AST | 12/12 | 6/6 | 0 |
| Signal-ownership AST | 12/12 | 6/6 | 0 |
| Prefix causality | 12/12 | 6/6 | 0 |
| Input-order invariance | 12/12 | 6/6 | 0 |
| Price-panel keys and order | 12/12 | 6/6 | 0 |
| Column alignment and dtype | 12/12 | 6/6 | 0 |
| Column ownership and aliasing | 12/12 | 6/6 | 0 |
| Tradability and next bar | 12/12 | 6/6 | 0 |

Overall treatment sensitivity was 1.000 with Wilson 95% interval 0.9657-1.0000; specificity was 1.000 with interval 0.9336-1.0000. The compile/execute baseline had sensitivity 0.000 (0.0000-0.0343) and specificity 1.000 (0.9336-1.0000). These intervals describe only the frozen mutation sample.

## S8. Internal equivalence and performance

### S8.1 Protocol

The synthetic generator used seed 20260812, deterministic OHLCV construction, start date 2022-01-03, code prefix 30, missing-score modulus 211, and eligible modulus 7. Each worker performed two warm-up calls and three calibration calls, then selected 3-4,096 calls to target approximately 0.5 s per measurement. Each case contained 20 reference/panel-native pairs. Ratios are panel-native/reference. Intervals are paired bootstrap 95% intervals with 10,000 samples.

The reference path and panel-native path consume equivalent inputs and produce a canonical output digest. Any unequal pair would invalidate interpretation; all 140 pairs were equal.

### S8.2 Complete ratio results

| Case | Wall ratio (95% interval) | CPU ratio (95% interval) | RSS ratio (95% interval) |
| --- | --- | --- | --- |
| K1 index medium | 1.383 (1.343-1.423) | 1.373 (1.321-1.424) | 1.107 (1.094-1.120) |
| K2 index large | 1.471 (1.451-1.492) | 1.474 (1.453-1.496) | 1.173 (1.151-1.196) |
| K3 selection kernel medium | 0.432 (0.424-0.440) | 0.434 (0.424-0.444) | 1.132 (1.128-1.137) |
| K4 selection kernel large | 0.411 (0.403-0.421) | 0.408 (0.398-0.419) | 1.262 (1.253-1.272) |
| K5 quote large | 1.014 (0.988-1.040) | 1.019 (0.997-1.041) | 1.361 (1.359-1.362) |
| K6 selection end-to-end medium | 1.125 (1.078-1.169) | 1.117 (1.068-1.161) | 0.989 (0.983-0.997) |
| K7 selection end-to-end large | 1.225 (1.196-1.255) | 1.233 (1.196-1.271) | 0.954 (0.949-0.959) |

Selection-only kernels are faster, but index construction and complete selection are slower. This decomposition is the intended performance conclusion; no aggregate or universal speedup is claimed.

## S9. Real-command scaling

The scaling protocol froze the final strategy, original 1,956-code universe, costs, execution contract, six-slot portfolio, and 250-trading-day context. Each timed run includes new parent and protected-worker processes, data loading, contracts, features, signals, selection, accounting, metrics, and artifact writing. Threads were set to one for common numerical libraries. Process-local caches were new; OS file cache was not flushed. Window order varied by round.

| Round | Sequence | Window | Wall (s) | Peak RSS (GiB) | Digest prefix |
| ---: | ---: | --- | ---: | ---: | --- |
| 1 | 1 | 2025 | 16.246 | 2.802 | 535f94cf0504 |
| 1 | 2 | 2024-2025 | 17.519 | 4.593 | 3e363e0a56da |
| 1 | 3 | 2023-2025 | 23.482 | 5.659 | bf4db2972ff0 |
| 1 | 4 | 2021-2025 | 25.340 | 6.928 | 8d170abce8fa |
| 2 | 1 | 2021-2025 | 23.869 | 6.484 | 8d170abce8fa |
| 2 | 2 | 2023-2025 | 17.663 | 5.574 | bf4db2972ff0 |
| 2 | 3 | 2024-2025 | 17.799 | 4.673 | 3e363e0a56da |
| 2 | 4 | 2025 | 17.699 | 3.483 | 535f94cf0504 |
| 3 | 1 | 2023-2025 | 17.166 | 5.623 | bf4db2972ff0 |
| 3 | 2 | 2025 | 14.908 | 3.549 | 535f94cf0504 |
| 3 | 3 | 2021-2025 | 21.592 | 6.580 | 8d170abce8fa |
| 3 | 4 | 2024-2025 | 15.763 | 4.510 | 3e363e0a56da |

All three runs within each window produced one digest. The five-year digest matched the first-passage/replay digest exactly. Stage timings are nested and must not be summed as mutually exclusive shares. Returns across windows are intentionally omitted because the windows are scaling inputs, not independent financial tests.

## S10. Reproduction commands

Run commands from the repository root with the dependencies and authorized data panel installed. Output directories must not already exist for replay and scaling commands.

### S10.1 Verify identities

```powershell
Get-FileHash -Algorithm SHA256 tools/paper_experiments/protocol_longitudinal_search_20260812.json
Get-FileHash -Algorithm SHA256 strategy_library/generated/codex_paper_2021_2025_target_search.py
Get-FileHash -Algorithm SHA256 data/panel_cache/stock_daily.parquet
```

### S10.2 Replay the final strategy

```powershell
python tools/paper_experiments/final_strategy_replay.py `
  --protocol tools/paper_experiments/protocol_codex_system_validation_v2_20260812.json `
  --output-dir output/paper_experiments/reproduction/final_strategy_replay_v2
```

### S10.3 Rerun the contract benchmark

```powershell
python tools/run_paper_experiments.py contracts `
  --protocol tools/paper_experiments/protocol_contract_benchmark_20260812.json `
  --output-dir output/paper_experiments/reproduction/contracts
```

### S10.4 Rerun internal performance pairs

```powershell
python tools/run_paper_experiments.py performance `
  --protocol tools/paper_experiments/protocol_codex_system_validation_v2_20260812.json `
  --output-dir output/paper_experiments/reproduction/performance
```

### S10.5 Rerun real-command scaling

```powershell
python tools/paper_experiments/real_workflow_scaling.py `
  --protocol tools/paper_experiments/protocol_real_workflow_scaling_20260812.json `
  --output-dir output/paper_experiments/reproduction/real_workflow_scaling
```

### S10.6 Rebuild figures and manuscript

```powershell
python tools/paper_experiments/render_submission_figures.py `
  --performance-report output/paper_experiments/codex_system_validation_20260812/performance_v2/report.json `
  --search-trace output/paper_experiments/codex_longitudinal_search_20260812/trace.json `
  --scaling-report output/paper_experiments/codex_system_validation_20260812/real_workflow_scaling/report.json `
  --output-dir docs/paper_submission/figures

python tools/paper_experiments/build_submission_docx.py `
  --source docs/paper_submission/softwarex_manuscript.md `
  --output docs/paper_submission/jshs_softwarex_manuscript.docx
```

The completed interactive search is audited from its frozen protocol, per-iteration records, and trace. It is not presented as a single unattended reproduction command because Codex's source changes were adaptive research decisions. A new independent replication should begin from the frozen initial template and request, preserve a fresh complete trace, and must not reuse the final source.

## S11. Primary evidence locations

- Search protocol: `tools/paper_experiments/protocol_longitudinal_search_20260812.json`
- Search trace: `output/paper_experiments/codex_longitudinal_search_20260812/trace.json`
- Iteration records: `output/paper_experiments/codex_longitudinal_search_20260812/iterations/iteration_XXXX/record.json`
- Final strategy: `strategy_library/generated/codex_paper_2021_2025_target_search.py`
- Replay protocol: `tools/paper_experiments/protocol_codex_system_validation_v2_20260812.json`
- Replay report: `output/paper_experiments/codex_system_validation_20260812/final_strategy_replay_v2/report.json`
- Contract protocol: `tools/paper_experiments/protocol_contract_benchmark_20260812.json`
- Contract report: `output/paper_experiments/codex_system_validation_20260812/contracts_v3/report.json`
- Performance report: `output/paper_experiments/codex_system_validation_20260812/performance_v2/report.json`
- Scaling protocol: `tools/paper_experiments/protocol_real_workflow_scaling_20260812.json`
- Scaling report: `output/paper_experiments/codex_system_validation_20260812/real_workflow_scaling/report.json`

## S12. Interpretation cautions

- Historical constraint satisfaction is not future prediction or investment advice.
- The final strategy is heavily adapted to one historical interval.
- The freeze-date universe is not point-in-time and can contain survivorship/listing-status bias.
- One adaptive trace does not estimate candidate rarity or search success probability.
- Codex model identity, revision, seed, token usage, and reasoning setting were not exposed.
- The experiment does not isolate financial knowledge from coding ability or template support.
- Contract coverage is limited to modeled faults and does not sandbox generated Python.
- Component ratios use internal references and synthetic inputs, not external frameworks.
- Absolute performance was measured on one Windows host; three scaling repeats are descriptive.
- A public immutable release, DOI, author metadata, and data-license review remain necessary before journal upload.
