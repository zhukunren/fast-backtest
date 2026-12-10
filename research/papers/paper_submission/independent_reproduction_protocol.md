# Independent Reproduction Protocol

> This protocol is pinned to the immutable evaluated release (`softwarex-v1.0.0`). Its paper-experiment,
> D4, and panel-native benchmark commands are historical release commands; those runners and focused tests
> are intentionally absent from the current checkout after 2026-09-01. Do not interpret the commands below
> as a promise that the current source tree can recreate the archived reports.

## Purpose and claim boundary

This protocol is the entry point for a party who was not involved in the reported JSHS workflows. It separates four questions that require different evidence:

1. Is the released artifact complete, immutable, and internally consistent?
2. Can its local-price software and retained evidence be checked without licensed market data?
3. Can the modeled contract benchmark be reproduced from synthetic inputs?
4. Can an authorized party replay the frozen strategy against the identified market panel?

Passing these stages reproduces the released evaluator and evidence checks. It does not recreate the original adaptive Codex decisions, make the six campaign tasks independent, or turn the known 2024-2025 outcomes into a newly sealed test.

## Release prerequisites

Do not begin from a retired or partial package. Obtain the evaluated V1 research snapshot identified by all of the following:

- the public repository recorded in manuscript metadata C2;
- the immutable release tag cited by the article;
- the archival DOI for that exact tag;
- `snapshot_manifest.json` at the release root; and
- `CITATION.cff` containing the confirmed authors, title, release version, and DOI.

For this release, use GitHub tag `softwarex-v1.0.0`, release URL `https://github.com/zhukunren/jshs-softwarex-snapshot/releases/tag/softwarex-v1.0.0`, and Zenodo DOI `https://doi.org/10.5281/zenodo.21979118`.

Record the repository URL, tag, DOI, resolved commit, retrieval date, operating system, Python version, and dependency versions. A moving branch or an untagged archive is not an independent-reproduction input.

## Stage 1: verify release identity without executing project code

Start from a fresh checkout or DOI archive. Confirm that the checkout is clean and that the tag resolves to the expected commit. Review `LICENSE`, `THIRD_PARTY_NOTICES.md`, `snapshot_manifest.json`, and the licensed-data declaration before installing dependencies.

The manifest must declare the artifact as the evaluated V1 runtime and paper evidence, not a package subset. It must state that the vendor market panel is not redistributed. Do not add data or run tools inside this checkout until the initial manifest audit has passed.

## Stage 2: cache-disabled local-price verification

Install the dependencies declared by the release in an isolated environment. From the snapshot root, run:

```powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
python -B tools/paper_experiments/audit_research_snapshot.py
python -B -m pytest tests/test_paper_experiments.py -q -p no:cacheprovider
python -B tests/test_offline_smoke.py
python -B tools/paper_experiments/audit_research_snapshot.py
```

The second manifest audit is required: it confirms that the tests did not leave bytecode, pytest caches, modified evidence, or unmanifested files. Snapshots built from the 24 August 2026 runtime revision include local price, stock-catalog, and trading-calendar fixtures. Their release-provided `.github/workflows/research-snapshot-offline.yml` runs the same cache-disabled test and audit boundary on GitHub Actions without dependency or test-result caching and without a market-data secret. Earlier immutable archives remain governed by the `REPRODUCING.md` stored inside those archives.

Expected outcome:

- both snapshot audits report `ok` with no failures;
- every focused paper-experiment test passes;
- the local-price smoke completes without a token, account, or external market-data file; and
- the checkout remains byte-for-byte consistent with `snapshot_manifest.json`.

## Stage 3: re-audit retained workflow evidence

The longitudinal trace audit is read-only when its output is directed outside the snapshot:

```powershell
python -B -m tools.paper_experiments.workflow_trace_audit `
  --protocol reproduction/protocol_workflow_trace_audit.json `
  --output ../jshs_workflow_trace_reproduction.json
```

Expected longitudinal result:

- 22 unique candidate sources and 21 source transitions;
- state counts of 21 `Unmet`, one `Passed`, and zero `Invalid`;
- first passage at candidate 22; and
- a normalized final-evaluation digest of `8d170abce8fae6cde833d2217e0bcf16b18d965d5c96dc79638c123e79716981` in the retained replay evidence.

The six-task command rewrites `report.json` and `audit.json` with a new audit timestamp. Run it only on a new copy outside the immutable snapshot:

```powershell
Copy-Item -Recurse `
  evidence/prospective_multitask_workflow `
  ../jshs_campaign_audit_copy
python -B -m tools.paper_experiments.prospective_multitask_workflow `
  --evidence-root ../jshs_campaign_audit_copy `
  audit
```

Expected campaign result:

- 28 contiguous, evaluator-valid development candidates across six tasks;
- first-passage candidates 9, 3, 4, 4, 3, and 5;
- six terminal source hashes matching their sealed source copies;
- six sealed records classified `Unmet`; and
- zero audit failures.

These checks reclassify retained evidence. They do not call Codex or regenerate candidate decisions.

## Stage 4: reproduce the synthetic contract benchmark

Write all new results outside the immutable snapshot:

```powershell
python -B tools/run_paper_experiments.py contracts `
  --protocol tools/paper_experiments/protocol_contract_benchmark_20260812.json `
  --output-dir ../jshs_contract_reproduction
```

Expected result across 162 frozen samples:

| Evaluator | Faults detected | Clean controls accepted | Sensitivity (Wilson 95% interval) | Specificity (Wilson 95% interval) |
| --- | ---: | ---: | ---: | ---: |
| Generic Python compile plus one successful execution when applicable | 0/108 | 54/54 | 0.000 (0.000-0.034) | 1.000 (0.934-1.000) |
| Declared JSHS domain contracts | 108/108 | 54/54 | 1.000 (0.966-1.000) | 1.000 (0.934-1.000) |

The generic comparator is deliberately narrow. It is not a complete backtester, agent-feedback arm, or developer-productivity baseline. A mismatch in sample count, completion state, labels, or any expected cell is a failed reproduction until explained.

## Stage 5: authorized real-data replay

This stage is optional for reviewers without lawful access to the source data. Perform it in a writable copy made after Stages 1-4, because adding the panel intentionally changes the release boundary.

1. Acquire the daily panel through the source and authorization procedure recorded in `data/panel_cache/stock_daily.manifest.json`.
2. Place it at `data/panel_cache/stock_daily.parquet` in the writable copy.
3. Compute its SHA-256 and require the exact value `204857163855950700f53b8e84a4dbdd4edad7ad052ff6f21e0ce0bdbca9b83e`.
4. Confirm the manifest schema, date span, row count, security count, required columns, and duplicate-key result before evaluation.
5. Run the frozen replay into a new directory outside the snapshot copy:

```powershell
python -B tools/paper_experiments/final_strategy_replay.py `
  --protocol reproduction/protocol_codex_system_validation_v2.json `
  --output-dir ../jshs_final_strategy_reproduction
```

Expected result: three completed replays with identical normalized digest `8d170abce8fae6cde833d2217e0bcf16b18d965d5c96dc79638c123e79716981`. Report host-dependent wall time and peak RSS descriptively; they are not pass criteria for financial identity.

The six published 2024-2025 outcomes are already known. Rerunning them can test implementation repeatability, but it must be labeled a post-publication replay rather than a new sealed validation.

## Reuse with a new objective, panel, or coding agent

For a new study, keep the software/evidence boundary explicit:

1. Record the release tag, agent/provider identity, prompt or operating instructions that can be disclosed, panel identity, schema mapping, universe construction, execution rules, costs, strict objective operators, and validation design before authoring.
2. Use `capabilities` and `fields` only as needed, create the rule-family module with `scaffold`, and use `backtest` for same-module development revisions.
3. Preserve every source, source hash, structured summary, state, command, and decision rationale. `Invalid` results are implementation evidence, not financial observations.
4. Stop development at the declared first valid joint pass or a separately declared cancellation/infrastructure condition.
5. Invoke `validate` only under an explicit promotion or validation protocol that was not used for candidate feedback.
6. Report deviations and all negative validation outcomes. Do not compare completion time, candidate count, or success with this paper unless the agents, tasks, budgets, feedback, data, and measurement rules form a valid comparative design.

## Reproduction report checklist

A third-party report should include:

- release URL, tag, DOI, commit, and manifest SHA-256;
- environment and dependency inventory;
- whether the party was independent of the original workflows;
- commands and exit codes for every completed stage;
- test count and failures, if any;
- trace, campaign, contract, and replay digests or aggregate results;
- data authorization route and panel hash, without redistributing restricted data;
- all deviations, substituted dependencies, and unresolved mismatches; and
- a conclusion scoped separately to artifact integrity, offline execution, retained-evidence audit, synthetic contract behavior, and authorized real-data replay.

Independent reproduction remains unestablished until a separate party publishes such a report. Same-host replay by the original project does not satisfy that condition.
