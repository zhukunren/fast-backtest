# V1 D4-D5 Release Evidence

Status: D4 completed for the V1 backend scope; D5 completed for the local V1 backend cutover

Last verified: 2026-07-17

This record binds the V1 backend cutover conclusion to immutable local evidence.
`output/` remains excluded from Git, so every cited report is identified by its
relative path and SHA-256. The raw reports and worker artifacts remain under
`output/tools/v1_d4/verified_0aa2cc8/`; this document is the tracked evidence
index, not a replacement for those files.

A complete portable local bundle is stored at
`output/tools/v1_d4/archive/v1_d4_evidence_0aa2cc8_20260717.zip`:
`10,070,714` bytes, `6608` ZIP entries, SHA-256
`18e07149fbff9235d7188c099357884ed4e43ba533669cb648df45584306d7ef`.
It contains the full `verified_0aa2cc8` evidence tree and the external harness.
The bundle is local and gitignored; it is not an external signature or remote
append-only archive.

## Release Identity

- Baseline: `c2c98c0667d89b2b0da27b4fc2830a23728709ae`.
- Runtime candidate: `0aa2cc8694f91a718fb8d72751ef0a3d00937304`.
- The D5 documentation/CI successor may have a later Git SHA, but it must not
  change runtime files covered by this evidence.
- Panel SHA-256: `4de9a39439d41c4f3b69a63e676cffbc4dc481d1f3df1a0e61a9704e0ec68930`.
- Trade-calendar SHA-256: `0ef7be00fd51bae29e9242ae3935c6ce0ca4ee28045b01b4209c3db887594095`.
- Stock-code list SHA-256: 20
  `a14c6461779ded9eb836295a52fad1b7aab43d8cb548b8f9b1b81ecd7b550231`,
  100 `bf33c124ffb4b6d8cf06cc143dcc78b6fc4f4654e12edc5889c4ef771d053890`,
  500 `849c260f2ab580c9186969ac3f5c48d76daba03068a2244ba6e3d7f17f20e01f`.
- S0 deviation ledger SHA-256:
  `62993a95457d914c9bf42d25ce9eaba3419683942f91f26fb12af2644d8eed4d`.
  That file is frozen because its identity is embedded in the canonical reports.
- `constraints-ci.txt` SHA-256:
  `e51ab3ec7ad1ffcfb17dcd1e459a0cce14633cc3b9fd4eae2cc0f3596972c9fa`.
- External harness SHA-256:
  `45db51cc37db82a063a76ac081a252500800bc3a9109054096df5e78b1778444`.

## Correctness And Rollback

| Evidence | Result | SHA-256 |
| --- | --- | --- |
| `matrix_20_short/canonical_matrix.json` | five engines pass; approved deviations only | `c61a33f1300c91e62d88f6d55cbd139b6a01c5448e80dc497b16a1d4fd045072` |
| `long_500_legacy/canonical_matrix.json` | 500-stock legacy, 2024-01-02 through 2025-12-31, consistent | `ea54180da267781f05e6625ade7ccecc78e22a3cf95c39d77e7c1721a186d9b4` |
| `topn_500_generation_drill/generation_rollback_drill.json` | direct/session generations and complete old-release rollback pass, 9/9 checks | `3c7e7dd0a982cda116a9b6fee12101faa437406e834601a27a3e7e1335eede89` |
| `topn_slice_2025-05-16.json` | expected empty slice, `topn_slice_missing` | `b91f1e75d256097fe9ae4e79af8360e0a3a3a144f67d3335c1122e05026ca10c` |
| `topn_slice_2025-05-20.json` | `300061.SZ`, score `2.333572211451217` | `1d89e8ff8662e6ea2245a777eb730560c794dd187285d1802ce7eb4261ad4344` |

The rollback drill proves that the old release cannot read or overwrite the
candidate generation, that the candidate generation tree remains unchanged,
and that the candidate current pointer is restored. It explicitly excludes the
Web cache/integration workstream through `D4-SCOPE-001`.

## Performance Matrix

The final matrix is
`output/tools/v1_d4/verified_0aa2cc8/release_performance_matrix_final_v2.json`,
SHA-256 `02b27bf94f428f6f8a0718c894c51e4156206737459da84d084f1feae169844e`.
Its evaluator SHA-256 is
`11a51f50e18b93ecb024b5d4e18e7f871efc4aa7d396c94a88b51f2d29cbc9da`.
All global identity checks pass and `failed_engines` is empty.

| Engine | Superblocks | Elapsed gmean / 95% CI | Decision gmean / 95% CI | RSS gmean / 95% CI | Effective result |
| --- | ---: | --- | --- | --- | --- |
| `legacy` | 30 | `0.98705` / `[0.97529, 0.99896]` | `0.99937` / `[0.98217, 1.01686]` | `1.00101` / `[0.99902, 1.00301]` | pass, all local |
| `slot` | 60 | `1.00426` / `[0.99219, 1.01649]` | `1.01139` / `[0.99784, 1.02512]` | `1.00216` / `[0.99256, 1.01184]` | local decision remains failed; identical-input `slot_broker` donor only |
| `slot_broker` | 30 | `0.98432` / `[0.95848, 1.01086]` | `0.99127` / `[0.96497, 1.01829]` | `1.00725` / `[0.99123, 1.02353]` | pass, all local |
| `broker` | 30 | `0.99535` / `[0.97552, 1.01559]` | `1.01041` / `[0.98056, 1.04117]` | `1.00258` / `[1.00088, 1.00428]` | local decision remains failed; identical-input `legacy` donor only |
| `fixed_rebalance` | 240 | `1.00021` / `[0.98883, 1.01172]` | not compared | `1.00535` / `[1.00439, 1.00631]` | pass, all applicable checks local |

No elapsed, RSS, engine/projection, identity, or environment result is borrowed
between engines. The `slot` and `broker` source reports remain red and are not
rewritten. Shared-decision substitution requires exact candidate/baseline,
harness, panel, stock list, calendar, date, strategy, environment, profile
input, measurement protocol, and signal-count identity.

The fixed-rebalance source campaign initially failed only the elapsed CI. The
predeclared 30+210 sample plan was preserved. A frozen combiner limitation
accepted only `decision_build` extensions, so a post-execution compatibility
repair was recorded rather than changing the plan or evidence:

- frozen combiner: `b29e8f33f7fc3b1e8528fc4ccdca1b8d41daf0fe25b4a80fbf95c1843388d4f2`;
- repair combiner: `deaa8a0d0c04a7ef74ab8879e3d94d293b4f9b8f477501d48a527d423ba25153`;
- deviation manifest: `ca9ece032896d8a35ec2937a6d69f9f34b1fd1cc839252b60cee0b24d949e798`;
- combined report: `f3f4faff8b2a252d7caba54e1ec81049b517be305cf7e0eb41e41ba3e9d18ced`.

The repair verifies that all statistical function source is identical to the
frozen combiner, changes no threshold, removes no sample or outlier, and leaves
the original failed invocation without a durable output artifact.

## Quality Gate

The clean no-performance preflight at runtime candidate `0aa2cc8` is
`quality_preflight_no_perf.json`, SHA-256
`1aaabf2f949bf6ec6f8645676a5380c66f85a7cb1b0a9876246f66e86193a61f`:
`1423 passed`, coverage `76.5%`, both Mypy suites, Ruff, release audits,
maintainability and complexity all pass with `identity_stable=true` and
`dirty=false`.

The clean gate on documentation successor `51feaf1` is
`output/tools/v1_d4/final/full_quality_gate_clean.json`, 10,611 bytes,
SHA-256 `f0cad4491e5bffd33832c3811cc7d9627a9557dbfe5a1b2a34d21907b058efc3`.
It completed all 20 steps in 438.399 seconds with `1424 passed`, coverage
`76.47%`, compare time `0.047s`, process-tree RSS `91.1 MiB`, both Mypy
suites, Ruff, frontend build, and the 500 KB bundle audit. Its start/end Git
identity is clean `51feaf1` and `identity_stable=true`.

The final tag-bound documentation successor runs the same gate without
overwriting either earlier report:

```powershell
python tools/full_quality_gate.py --profile full --include-web-build --json-out output/tools/v1_d4/final/full_quality_gate_release.json
```

The tag-bound report must satisfy `ok=true`, `status=completed`,
`identity_stable=true`, and clean start/end Git identity. Performance smoke
attempts made while the Web service and other agents were concurrently active
failed their unchanged budget and are not selected as release evidence; the
final isolated full gate must pass without changing its baseline or tolerance.

The first full-gate report is retained at
`output/tools/v1_d4/final/full_quality_gate.json`. It has `status=failed`,
`failed_step=web_frontend_build`, and `identity_stable=true`: every preceding
backend step passed, but the isolated worktree had not yet run `npm ci`, so
`vue-tsc` was unavailable. After installing exactly from `package-lock.json`,
the standalone frontend build passed without tracked changes. The final gate
uses distinct clean/release report paths and does not overwrite that failure
record. The documentation successor adds one public-release
contract test, so its full V1/Web count is `1424 passed`; the runtime candidate
preflight count above remains frozen at `1423 passed`.

## Scope And Cutover

- Web cache/integration is not read, modified, or certified by this release.
  See `V1_D4_SCOPE_EXCEPTION_LEDGER_2026-07-17.json`.
- V2/V3 remain independent and are not compensating evidence.
- The annotated internal tag is `v1-composable-cutover-20260715`. Public
  release workflow filters do not treat this internal tag as a package release.
- `local-main` is fast-forwarded to the tagged documentation successor. The
  checked-out `cutover/v1-composable-d4-d5-20260715` coordination branch is not
  force-moved because its root worktree contains parallel Web changes; those
  changes must be protected before that branch is reconciled.
- No remote push is part of this cutover operation.
