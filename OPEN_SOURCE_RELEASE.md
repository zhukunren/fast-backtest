# Open-Source Release Guide

This checkout is the full JSHS development workspace. It contains internal
engines, V2/V3 projects, research records, local integration code, and benchmark
evidence that are not part of the public package. Do not publish the repository
root as-is.

## Public Boundary

The public release is the exported `jshs` snapshot produced by the repository's
export tool. It contains the stable package under `src/jshs`, synthetic examples,
public tests, public documentation, packaging metadata, and the release CI.
The public documentation is intentionally limited to installation, quickstart,
strategy, data, API, licensing, and limitations pages. V2/V3 projects, Web
strategy snapshots, generated research candidates, benchmark evidence, and
release-process documents are intentionally excluded. At most, a reference
example may explain an authoring interface; it is not a published trading
strategy or result.


Create and verify a candidate from a clean checkout:

```powershell
python tools\audit_open_source.py
python tools\audit_public_hygiene.py
python tools\audit_sample_data.py
python tools\export_public_repo.py --target output\public_repo_release --clean
python tools\smoke_public_snapshot.py --target output\public_repo_smoke --skip-installed-wheel-smoke
```

The final snapshot smoke should be run without
`--skip-installed-wheel-smoke` before publishing. Publish the contents of
`output\public_repo_release` as a separate repository or a deliberately
curated release branch. Never publish `output/`, `dist_public/`, local data, or
the full internal workspace by accident.

## Paper Research Snapshot

The small public `jshs` package is not the V1 system evaluated by the SoftwareX
manuscript. A paper release must use a separate, reviewed research snapshot that
contains the complete V1 command/runtime surface plus the frozen paper strategy,
protocols, non-sensitive reports, figure code, focused tests, and a SHA-256
manifest. Its exact inclusion and exclusion rules are defined in
`docs/paper_submission/research_snapshot_release.md`.

Do not cite the alpha wheel as the evaluated artifact. Do not add licensed market
data merely to make the snapshot self-contained; publish acquisition guidance,
schema, manifest identity, and panel hash instead. Export the research snapshot
from a clean reviewed commit, audit it separately, tag it immutably, and archive
the exact snapshot under the DOI used by the article.

## Before Pushing

- Run a secret scanner against the current tree and all Git history. Rotate any
  credential that has ever been committed; deleting it from the current tree is
  not sufficient.
- Confirm that every bundled file is authored by the project or has a license
  permitting redistribution. The public sample OHLCV files are synthetic;
  vendor and real-market data must stay outside the public snapshot.
- Review the exported file list and generated diff for personal names, local
  paths, database hosts, run metadata, private strategy code, and credentials.
- Use a new public repository (preferred) when the internal Git history contains
  private work. An orphan branch is acceptable only after private refs are removed
  and the hosting visibility has been verified. Do not rewrite or force-push the
  internal repository without a separate backup and an explicit review.
- Confirm the MIT license, dependency licenses, release version, changelog, and
  security-reporting process before tagging a release.

## Codex Companion Plugin

The source-controlled `jshs-strategy-research` plugin is a companion to the complete checkout, not a replacement for the curated public `jshs` snapshot. It contains only Codex skills, a manifest, a local marketplace descriptor, and bundle tests. It must not add the engine, real or vendor market data, `output/`, credentials, or private run artifacts to a public release.

Before publishing the plugin, run the plugin validator, `python tests/test_codex_plugin_bundle.py`, and the repository authoring gate. Test installation from a clean checkout and keep the standard marketplace copy at `.agents/plugins/marketplace.json` when the target Codex host requires that path.

## Local Configuration

Use `config/config.example.ini` and `.env.example` as templates. Store actual
passwords, vendor tokens, Web admin tokens, database URLs, and absolute paths in
ignored local files or environment variables only.

## Data and Research Disclaimer

The package is an offline backtesting library, not a data vendor or investment
adviser. Backtest results depend on data quality, corporate actions, trading
costs, execution assumptions, survivorship treatment, and point-in-time
availability. Users are responsible for obtaining data legally and validating
results before any research or production use.
