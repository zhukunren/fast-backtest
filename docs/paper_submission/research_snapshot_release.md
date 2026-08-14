# Evaluated V1 Research Snapshot

The SoftwareX release must identify the software actually evaluated in the article. The standalone `jshs` 0.1.0a1 wheel is a smaller alpha API and cannot be used as the paper artifact by itself.

## Required contents

- V1 runtime source needed by `tools/codex_strategy.py backtest`: `app`, `backtest`, `config`, `core`, `data`, `integrations`, `runtime_lifecycle`, `strategies`, `strategy_library`, and `trading`.
- Canonical command and its direct tooling dependencies under `tools/`.
- The final first-passage rule module.
- Paper experiment runners, workers, frozen protocols, and focused tests.
- Non-sensitive longitudinal trace, excluded feedback-experiment audit record, replay reports, trading sensitivities, contract report, internal parity/performance report, and real-command scaling report.
- Manuscript source, supplement, figures, figure-generation code, release notes, environment/dependency metadata, and a SHA-256 file manifest.
- Synthetic/offline data sufficient to run smoke tests without a vendor account.

## Required exclusions

- Market-data files whose licenses prohibit redistribution.
- Credentials, auth files, tokens, database URLs, local configuration, and host-specific paths.
- Private/generated strategies unrelated to the paper.
- Web runtime caches, user workspaces, local databases, temporary files, and excluded/failed experiment candidates unless retained in a clearly labeled audit appendix.
- V2/V3 projects and unrelated product surfaces not required by the evaluated V1 command.

## Licensed data boundary

The release must document the panel schema, date span, row/security counts, acquisition and authorization procedure, price-adjustment limitations, manifest hash, and panel SHA-256. Authorized users can then verify identity and rerun the final evaluator. This supports reuse without claiming that restricted data are openly redistributable.

## Release gate

1. Commit the reviewed manuscript, source, tools, protocols, tests, and release metadata.
2. Start from a clean commit and run the full V1 release audit and quality gate.
3. Export only the declared research-snapshot surface and add the non-sensitive ignored reports deliberately.
4. Run secret, path, license, and manifest audits on the exported tree.
5. Rerun the offline smoke and focused paper tests from the exported snapshot.
6. Confirm that the final-evaluation source, protocol, universe, and normalized digest match the article.
7. Publish an immutable tag, archive the exact snapshot, mint a DOI, and place those identifiers in the manuscript.

SoftwareX's March 2026 article template requires the code metadata table to use fields C1-C8 and requires a public GitHub repository with a documented README and license file. The release checklist must therefore verify the GitHub URL, README, and license file before upload; a private or nonexistent remote is not a valid C2 value.

Open-sourcing the complete reviewed snapshot resolves the software-artifact mismatch. It does not independently reproduce the adaptive Codex search, and it does not remove the need for authorized data or a separate-party reproduction study.
