# SoftwareX Submission Package

This directory contains the submission-facing materials for "JSHS: A Codex-Driven System for Auditable Rule-Strategy Search and Backtesting." The paper reports the project's intended product boundary: Codex repeatedly authors one deterministic rule strategy, while JSHS performs contract-checked historical backtesting and returns auditable evidence. It does not report tree models, fitted prediction, Qwen repair arms, relay-advertised providers, or hidden-oracle author comparisons.

## Package contents

- `softwarex_manuscript.md`: authoritative English manuscript source.
- `jshs_softwarex_manuscript.docx`: generated Word manuscript with completed structural, table-geometry, image, accessibility, comment, and revision audits. A page-render inspection is still required in an environment with LibreOffice or an interactive Word session.
- `supplementary_material.md`: detailed protocol, trace, replay, contract, performance, scaling, hashes, and reproduction commands.
- `cover_letter.md`: SoftwareX cover letter with author-authority placeholders.
- `highlights.txt`: five submission highlights.
- `author_metadata_and_declarations.md`: fields that require author confirmation.
- `figures/`: four 300-dpi PNG figures and matching vector PDFs.

## Completed technical evidence

- One pre-search protocol froze the real user request and first-passage rule.
- The complete search retained 22/22 valid iterations: 21 `Unmet`, one `Passed`.
- The first pass produced 506.0041% historical cumulative return, 7.4478% maximum drawdown, and 65.1934% completed-trade win rate.
- The final strategy is a pure deterministic rule module with no fitted model.
- Three of three isolated replays matched one normalized financial digest exactly.
- The contract benchmark detected 108/108 modeled faults and accepted 54/54 clean controls.
- All 140 internal reference/panel-native performance pairs matched exactly.
- Twelve of twelve real-command scaling runs completed with exact within-window digests.
- The paper experiment test module currently contains 14 passing tests.

The authoritative identities are listed in `supplementary_material.md`. The search ran in a dirty development worktree, so individual protocol, source, trace, report, and data hashes are used instead of representing the commit as a clean experiment snapshot.

## Remaining submission actions

The technical manuscript is complete, but the package must not be uploaded until the authors supply and propagate:

- author names/order, affiliations, corresponding-author address/email, and ORCIDs;
- funding, competing interests, acknowledgements, and author-specific CRediT roles;
- a reviewed public repository URL, immutable release tag, and archival DOI;
- documentation, support, issue-tracker, and data-availability URLs as applicable; and
- confirmation against the current SoftwareX author guide and submission template.

These are identity, policy, licensing, or external publishing actions rather than missing experiments. Do not alter frozen experimental values while applying the publisher's final template.

## Rebuild

The exact figure, DOCX, replay, contract, performance, and scaling commands are in `supplementary_material.md`. The Word artifact must be regenerated from `softwarex_manuscript.md` after any textual change and must pass a new render-and-page-inspection cycle before delivery.
