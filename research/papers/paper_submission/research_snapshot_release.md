# Evaluated V1 Research Snapshot

> Historical release record: the snapshot builder, audit runner, paper-experiment runners, and focused paper
> tests were part of the immutable evaluated release but were retired from the current checkout on 2026-09-01.
> The release archive, not the current source tree, is the executable reproduction boundary described here.

The SoftwareX release must identify the software actually evaluated in the article. The former standalone alpha package has been retired; the complete workspace is the paper artifact and cannot be split into a second package surface.

## Required contents

- V1 runtime source needed by `tools/codex_strategy.py backtest`: `app`, `backtest`, `config`, `core`, `data`, `runtime_lifecycle`, `strategies`, `strategy_library`, and `trading`.
- Canonical command and its direct tooling dependencies under `tools/`.
- The original first-passage rule module and all six terminal modules from the open-ended campaign.
- The generated paper reports, frozen protocol records, timestamped amendment, workflow audit results, and
  focused-test results retained in the immutable release archive.
- Non-sensitive longitudinal trace; the six-task bundle of 28 candidate sources/summaries, six terminal identities, and six sealed records; privacy-preserving workflow audit; excluded feedback-experiment audit; replay, sensitivity, contract, parity/performance, and scaling reports.
- Manuscript source, supplement, figures, figure-generation code, release notes, environment/dependency metadata, and a SHA-256 file manifest.
- The staged independent protocol under `research/papers/paper_submission/`, an identical root `REPRODUCING.md`, and a cache-disabled local-price GitHub Actions workflow that receives a configured TuShare token.
- Synthetic price data sufficient to run smoke tests with configured TuShare calendar access.
- The official SoftwareX template used by the deterministic DOCX builder and the generated submission DOCX. The template is the only retained file under the snapshot's `output/` path.

## Required exclusions

- Market-data files whose licenses prohibit redistribution.
- Credentials, auth files, tokens, database URLs, local configuration, host-specific paths, and the raw mixed Codex session log.
- Private/generated strategies unrelated to the paper.
- Web runtime caches, user workspaces, local databases, temporary files, and excluded/failed experiment candidates unless retained in a clearly labeled audit appendix.
- V2/V3 projects and unrelated product surfaces not required by the evaluated V1 command.

## Licensed data boundary

The release must document the panel schema, date span, row/security counts, acquisition and authorization procedure, price-adjustment limitations, manifest hash, and panel SHA-256. Authorized users can then verify identity and rerun the final evaluator. This supports reuse without claiming that restricted data are openly redistributable.

## Release gate

1. Commit the reviewed manuscript, source, active tools, and release metadata; historical experiment inputs
   and reports belong to the immutable release archive.
2. Start from a clean commit and run the full V1 release audit and quality gate.
3. Export only the declared research-snapshot surface and add the non-sensitive ignored reports deliberately.
4. Run secret, path, license, and manifest audits on the exported tree.
5. Rerun the local-price smoke and focused paper tests from the exported snapshot with a configured TuShare token.
6. Confirm that the original final-evaluation identity and the campaign's 28 candidates, six terminal sources, amendment, and six sealed outcomes match the article.
7. Verify that `CITATION.cff` matches the confirmed three-author order, includes Kunren Zhu's ORCID, records the release tag, and records the minted archival DOI in the post-archive working-tree metadata.
8. Publish an immutable tag, archive the exact snapshot, mint a DOI, and place those identifiers in the manuscript. This release gate is complete for `softwarex-v1.0.0` and `10.5281/zenodo.21979118`.

## Candidate build and local verification

Build the declared surface from the workspace root:

```powershell
python tools/paper_experiments/build_research_snapshot.py `
  --target output/paper_experiments/research_snapshot_v1_candidate
```

Then change to `output/paper_experiments/research_snapshot_v1_candidate` and run:

```powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:TUSHARE_TOKEN = "..."
python -B tools/paper_experiments/audit_research_snapshot.py
python -B -m pytest tests/test_paper_experiments.py -q -p no:cacheprovider
python -B tests/test_offline_smoke.py
python -B tools/paper_experiments/audit_research_snapshot.py
python -B -m tools.paper_experiments.workflow_trace_audit --protocol reproduction/protocol_workflow_trace_audit.json --output ../workflow_trace_audit_reproduction.json
```

## Final candidate verification on 17 August 2026

The rebuilt candidate contains 596 manifest-listed payload files plus `snapshot_manifest.json`, for 597 files in total. The exact cache-disabled sequence above completed successfully:

- the pre-test audit reported `[OK] research snapshot audit: files=597`;
- `tests/test_paper_experiments.py` reported `27 passed`;
- `tests/test_offline_smoke.py` reported `[OK] offline smoke passed` with the then-configured TuShare calendar access;
- the required post-test audit again reported 597 files, with no `__pycache__` or pytest-cache residue; and
- the independent workflow-trace rerun reported `valid=true`, 22 candidates, 21 source revisions, `Invalid=0`, `Unmet=21`, `Passed=1`, and first passage at candidate 22.

The reproduction report was written outside the manifest-bound tree as `output/paper_experiments/workflow_trace_audit_reproduction.json`; its SHA-256 is `240ff652373f6804bdd85bb03e0a8b32ca0c4423e53eda3a8192a2bc2cb21d62`. The required sequence was rerun on a clean audit copy containing exactly 597 files and no local `.git` metadata; the user-created Git repository metadata remains outside the immutable release payload. The exact snapshot is publicly released at `https://github.com/zhukunren/jshs-softwarex-snapshot/releases/tag/softwarex-v1.0.0` and archived at `https://doi.org/10.5281/zenodo.21979118`.

The campaign audit command rewrites its report and audit timestamp. Follow `REPRODUCING.md` and run it only on a fresh copy of `evidence/prospective_multitask_workflow` outside the manifest-bound snapshot.

The candidate is deliberately regenerated from declarations rather than copied wholesale from the workspace. The builder first verifies that the evaluated runtime paths have no tracked or untracked difference from commit `32853ad1b383aff927ab5335473770a9aefb3dce` and tree `e59a9e46584d951862710575678ab6fa4dfa63a7`. `snapshot_manifest.json` separately records every release-layer file's size and SHA-256 plus the original hashes of scrubbed evidence. The audit rejects unmanifested or modified files, restricted data formats, local caches, absolute workspace paths, common credential patterns, and inconsistent license metadata. Repository review, the immutable tag, and archival DOI have now been completed.

The submission package was checked against the current SoftwareX author guide and Elsevier generative-AI policy on 17 August 2026. The official Word template linked by the guide matches the retained template at SHA-256 `9FCF40EDE96A2F188EE4EF77134E0596D01E1B65FD9DB63F2874D29F2ECB916D`. The post-archive working-tree DOCX renders its author, correspondence, C1-C8/DOI, declaration, AI, and CRediT fields cleanly; this does not replace the remaining Editorial Manager conversion check.

SoftwareX's March 2026 article template requires the code metadata table to use fields C1-C8 and requires a public GitHub repository with a documented README and license file. The completed release checklist verified the GitHub URL, README, license, `REPRODUCING.md`, author-populated `CITATION.cff`, and archived immutable release; a private or nonexistent remote is not a valid C2 value.

Open-sourcing the complete reviewed snapshot resolves the software-artifact mismatch and permits re-audit of the retained longitudinal and six-task candidate traces. It does not regenerate the human-supervised adaptive Codex decisions, make the six related tasks independent, reverse their sealed failures, or remove the need for authorized data and a separate-party reproduction study.
