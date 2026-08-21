# SoftwareX Submission Package

This directory contains the submission-facing package for “JSHS: A Codex-Operated Workflow for Goal-Driven Rule-Strategy Production.” The paper positions JSHS as the operating workflow between a user's historical objective, a repository-operating Codex agent, and deterministic JSHS authoring and evaluation tools.

## Contents

- `softwarex_manuscript.md`: authoritative English manuscript source.
- `jshs_softwarex_manuscript.docx`: generated Word manuscript; the builder refuses to run while formal-result placeholders remain.
- `supplementary_material.md`: protocols, the original 22-candidate trace, the open-ended six-task amendment and all 28 candidate trajectories, six sealed outcomes, both audits, excluded experiment audit, sensitivities, repeatability, hashes, and commands.
- `cover_letter.md`: SoftwareX cover letter with confirmed author identity, affiliation, correspondence email, authorship declarations, acknowledgement, and public-data rights confirmation.
- `highlights.txt`: five submission highlights.
- `author_metadata_and_declarations.md`: confirmed author/affiliation/email/funding fields, authorship declarations, acknowledgement, workflow-operator attribution, public-data rights confirmation, and the 2026-08-17 SoftwareX/Elsevier policy review; only Editorial Manager conversion remains unchecked.
- `research_snapshot_release.md`: mandatory evaluated-V1 release boundary.
- `independent_reproduction_protocol.md`: staged third-party checks for release identity, cache-disabled local-price evidence with configured TuShare calendar access, the synthetic contract benchmark, and authorized real-data replay; exported as root `REPRODUCING.md`.
- `figures/`: four workflow-first main figures and four supplementary provenance/evaluator figures in 300-dpi PNG and vector PDF form after the current reports are rendered.

## Technical status

- The workflow positioning, real 22-candidate case, post-hoc trace audit, privacy-preserving supervision audit, trading sensitivities, replay, modeled-fault benchmark, exact-output pairs, and real-command scaling are complete.
- The amended six-task campaign is complete and audited: no task-level candidate or search-time ceiling, 28/28 valid development candidates, 6/6 development first passages (median candidate 4), and 0/6 joint passes when unchanged terminal sources were evaluated once on sealed 2024-2025 data. All six sealed returns were negative.
- The 162-sample contract benchmark now reports its narrow comparator explicitly: generic Python compile/one-execution detected 0/108 modeled faults, JSHS detected 108/108, and both accepted 54/54 clean controls. This is not an agent-feedback, productivity, or alternative-backtester comparison.
- The audited case contains 22 unique sources, 21 source transitions, one substantive user clarification, and one continuation message. It is human-supervised, not a zero-intervention autonomous run.
- The manuscript follows the March 2026 SoftwareX article template's five main sections and C1-C8 code-metadata table. The public GitHub repository, immutable tag, tagged reproduction guide, support email, issue tracker, and archival DOI are populated: `softwarex-v1.0.0`, `https://github.com/zhukunren/jshs-softwarex-snapshot/releases/tag/softwarex-v1.0.0`, and `https://doi.org/10.5281/zenodo.21979118`.
- Fan Jiang and Mengyao Yu are equal-contributing co-first authors, followed by Kunren Zhu as second and corresponding author. All three share the Soochow Securities Co., Ltd. affiliation. Author emails, Kunren Zhu's ORCID, the full correspondence address, author-specific CRediT roles, no-specific-grant funding statement, and no-competing-interest declaration are populated.
- The short-budget feedback comparison is excluded: 184/192 external generation calls failed, so it contributes no paired outcome or efficiency claim. Raw evidence is retained under `workflow_comparison_formal_included_20260813` with an explicit exclusion record.
- On 17 August 2026, the exported snapshot passed all 27 focused paper-experiment tests and the offline smoke with bytecode and pytest caching disabled.
- Markdown and DOCX generation contain hard gates against unresolved machine placeholders and invalid experiment reports.
- The document-skill `render_docx.py` workflow completed with portable LibreOffice 26.2.5.2, `pdf2image` 1.17.0, and Poppler 26.02.0, producing a 13-page PDF and page PNGs.
- Every rendered page was visually inspected with no clipping, overlap, missing glyphs, or broken tables/figures. The final DOCX accessibility audit reports zero high-, medium-, or low-severity findings.
- The author-confirmed 17 August 2026 DOCX contains 6 tables and 4 figures, records `Fan Jiang; Mengyao Yu; Kunren Zhu` in the Word author metadata, and contains no comments or tracked-change residue. A direct audit of all 15 Word XML parts found no comment parts, anchors, relationships, content-type overrides, revision elements, or `trackRevisions` setting. Its SHA-256 is `858C112252A2EBEE780A07F52D29F5F5DE92D2B0D6D96929A4C62E39E5EF3481`.
- The exported candidate passes the 597-file release audit (596 manifested payload files plus `snapshot_manifest.json`). The audit passed both before and after the focused tests and offline smoke, with no bytecode or pytest-cache residue.
- The independent workflow-trace rerun reports `valid=true`, 22 unique candidates, 21 source revisions, state counts `Invalid=0`, `Unmet=21`, and `Passed=1`, with first passage at candidate 22. The generated root `REPRODUCING.md` and cache-disabled offline CI workflow make those entry points visible to a separate party.
- The author-confirmed post-archive DOCX rebuild and re-audit on 17 August 2026 reported accessibility `high=0`, `medium=0`, `low=0`, zero comments, and zero revision elements. Pages 1-11 were byte-identical to the preceding reviewed version; pages 12-13 were visually rechecked after adding the author-approved acknowledgement, operator, and public-data rights declarations. This submission DOCX is a post-archive working-tree document; the immutable Zenodo ZIP remains unchanged.
- The current SoftwareX guide, reference rules, and official Word template were rechecked on 17 August 2026. The downloaded official template and retained `output/paper_experiments/softwarex_official_template.docx` have SHA-256 `9FCF40EDE96A2F188EE4EF77134E0596D01E1B65FD9DB63F2874D29F2ECB916D`; the Elsevier AI policy review confirmed that the manuscript's separate AI declaration names the tool, purposes, human oversight, and author responsibility. Local field QA found only the normal footer `PAGE` field, with all submission metadata rendered as visible text.

## Submission blocker requiring the submission environment

- Open the final DOCX once in Editorial Manager and inspect its converted preview. Local LibreOffice rendering is clean, but it cannot establish platform-specific conversion behavior.

The former standalone alpha package has been retired. The reviewed complete workspace is the only evaluated artifact and the only release surface; it must be cited and audited as a whole.

The March 2026 SoftwareX template requires a public GitHub repository with a documented README and license file. Use the complete workspace snapshot as the repository artifact; do not substitute a retired package subset.

## Rebuild

Exact experiment, figure, and DOCX commands are in `supplementary_material.md`. Any manuscript change requires a fresh DOCX build and render/page inspection. The final package must contain no unresolved machine placeholders.

Build the curated evaluated-V1 candidate with:

```powershell
python tools/paper_experiments/build_research_snapshot.py `
  --target output/paper_experiments/research_snapshot_v1_candidate
```

The reviewed local candidate path is `output/paper_experiments/research_snapshot_v1_candidate`; it is now explicit rather than a builder default. It contains the complete `tests_support` tree, the official SoftwareX template as the sole retained `output/` exception, the generated DOCX, focused tests, offline fixture, selected scrubbed evidence, root `REPRODUCING.md`, a cache-disabled offline CI workflow, and a SHA-256 manifest. Run the cache-disabled validation sequence in `research_snapshot_release.md`, ending with a second `python -B tools/paper_experiments/audit_research_snapshot.py` so test-created residue cannot pass unnoticed. The reviewed public release is fixed by GitHub tag `softwarex-v1.0.0` and Zenodo DOI `10.5281/zenodo.21979118`; the local candidate remains the rebuild and audit input, not a replacement for that immutable archive.
