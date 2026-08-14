# SoftwareX Submission Package

This directory contains the submission-facing package for “JSHS: A Codex-Operated Iterative Engineering System for Rule-Based Strategy Development.” The paper positions JSHS as a purpose-built IT system that converts manual rule-strategy search into a Codex-operated generate-evaluate-revise loop with domain-valid feedback and first-passage stopping.

## Contents

- `softwarex_manuscript.md`: authoritative English manuscript source.
- `jshs_softwarex_manuscript.docx`: generated Word manuscript; the builder refuses to run while formal-result placeholders remain.
- `supplementary_material.md`: protocols, complete trajectory, excluded experiment audit, sensitivities, repeatability matrix, supporting evaluator evidence, hashes, and commands.
- `cover_letter.md`: SoftwareX cover letter with author-authority placeholders.
- `highlights.txt`: five submission highlights.
- `author_metadata_and_declarations.md`: fields and confirmations requiring author authority.
- `research_snapshot_release.md`: mandatory evaluated-V1 release boundary.
- `figures/`: four main figures and two supplementary figures in 300-dpi PNG and vector PDF form after the current reports are rendered.

## Technical status

- The system positioning, real 22-candidate case, trading sensitivities, same-workspace replay, clean-source same-host replay, modeled-fault benchmark, exact-output pairs, and real-command scaling are complete.
- The manuscript follows the March 2026 SoftwareX article template's five main sections and C1-C8 code-metadata table. Author-controlled GitHub, documentation, and support fields remain open until the evaluated snapshot is published.
- The short-budget feedback comparison is excluded: 184/192 external generation calls failed, so it contributes no paired outcome or efficiency claim. Raw evidence is retained under `workflow_comparison_formal_included_20260813` with an explicit exclusion record.
- The focused paper-experiment tests pass (`18 passed` at the latest verification).
- Markdown and DOCX generation contain hard gates against unresolved machine placeholders and invalid experiment reports.
- The document-skill `render_docx.py` workflow completed with portable LibreOffice 26.2.5.2, `pdf2image` 1.17.0, and Poppler 26.02.0, producing a 14-page PDF and page PNGs.
- Every rendered page was visually inspected with no clipping, overlap, missing glyphs, or broken tables/figures. The DOCX accessibility audit reports zero high-, medium-, or low-severity findings.

## Submission blockers requiring author or external authority

- Complete author names/order, affiliations, corresponding-author details, ORCIDs, CRediT roles, funding, competing interests, and acknowledgements.
- Publish the reviewed evaluated-V1 research snapshot, create an immutable tag and archival DOI, and insert their public identifiers.
- Confirm vendor-data licensing and provide acquisition instructions without redistributing restricted data.
- Recheck the current SoftwareX author guide and AI-disclosure policy on the actual upload date.
- Open the final DOCX once in the journal upload environment to confirm platform-specific field rendering.

The existing `jshs` 0.1.0a1 package is not the evaluated V1 artifact. Citing or open-sourcing only that wheel does not resolve reproducibility or artifact-identity concerns.

The March 2026 SoftwareX template requires a public GitHub repository with a documented README and license file. The alpha package repository cannot be substituted for the evaluated V1 snapshot.

## Rebuild

Exact experiment, figure, and DOCX commands are in `supplementary_material.md`. Any manuscript change requires a fresh DOCX build and render/page inspection. The final package must contain no unresolved machine placeholders.
