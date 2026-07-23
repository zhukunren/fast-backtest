# Control-Plane Paper Artifact

This directory contains the frozen protocol, task corpus, manuscript sources,
and versioned aggregate evidence for the paper:

> Static Compliance Does Not Establish Runtime Acceptance: An Auditable Control Plane for
> LLM-Assisted Quantitative Strategy Development

The paper evaluates research-process conformance, governance enforcement,
replayability, and overhead. It does not claim that generated strategies are
profitable or investment-ready.

The completed exploratory LLM conformance experiment used 120 independent, ephemeral,
read-only Codex CLI sessions. The integrity-audited result is 52/60 hard-gate
passes for the minimal interface and 60/60 for the explicit contract. The
contract condition also produced null-handling warnings in 53/60 runs, so the
paper does not describe hard-gate passage as literal adherence to every prompt
instruction.

A post-hoc audit then evaluated the exact, hash-verified 120 generated sources
against the repository's native V1 interface. Ruff's selected correctness rules
passed `60/60` in both conditions, but neither condition produced a native-loadable
V1 module (`0/60` versus `0/60`). All sources omitted the required `Strategy`
binding. The contract arm also used unresolved helper imports in `60/60` sources
and a runtime-valid `sort_spec` shape in only `23/60`. This exploratory negative
result is why the manuscript distinguishes static conformance from bounded
runtime acceptance.
For calibration, all `17/17` same-repository strategy controls passed the
structural screen. Three were stopped by security preflight; all remaining
`14/14` loaded natively, and `11/14` passed every generic runtime oracle.
These conditional counts are not external clean labels or oracle-accuracy
estimates. The evidence also records the retrospective protocol, evaluator
file hashes, runtime versions, Git identity, and deterministic result hash.

The locally frozen supplementary evaluation adds a four-configuration
domain/security component ablation and ten fresh-process executions of the
canonical V1 `legacy` pipeline on one deterministic offline fixture. Detection
was `1/17`, `13/17`, `5/17`, and `17/17` for syntax only, syntax plus domain,
syntax plus security, and the full static/security preflight, respectively;
all configurations accepted `3/3` clean cases. The V1 aggregate metrics and
all bound identities matched in `10/10` repeats within the frozen `1e-12`
tolerance. These are same-environment repeatability results, not profitability
or real-market evidence.

Versioned evidence:

- `experiment_protocol.json`: frozen design and endpoints.
- `enhancement_protocol.json`: locally frozen supplementary ablation and V1
  replay protocol, including its pre-experiment amendment record.
- `tasks.json`: 20 Chinese A-share authoring tasks.
- `codex_output_schema.json`: model-response schema.
- `natural_corpus_audit_protocol.json`: explicitly post-hoc audit specification,
  structural-screen boundaries, runtime checks, and unsupported claims.
- `evidence/llm_conformance_analysis.json`: audited 120-cell aggregate and
  per-cell hashes/thread identities.
- `generated_sources/manifest.json` and its 120 `.py` files: exact extracted
  sources reconstructed from analysis-bound `result.json` envelopes. The
  manifest binds each source to its cell, result hash, byte count, and source
  hash; it is the default input to the natural-corpus audit.
- `evidence/control_plane_benchmark.json`: component ablation, governance,
  static-evidence replay, isolated V1 offline replay, and local overhead.
- `evidence/natural_corpus_runtime_audit.json`: exact-source structural, Ruff,
  native-load, generic-runtime, evaluator, environment, and Git identities.
- `evidence/research_governance_simulation.json`: fixed-design known-null,
  known-signal, and integrity-stress mechanism calibration.
- `evidence/execution_deviations.json`: excluded pilots, scheduler interruption,
  technical retries, and failed-attempt retention limitation.
- `evidence/artifact_manifest.json`: the repository identity frozen by the
  natural-corpus audit, all review-payload file hashes except its own, final
  PDF identity, and the verification summary. The exporter rejects stale file
  sets, sizes, or hashes before creating the bundle.
- `manuscript.tex` and `references.bib`: completed-evidence anonymous-review
  manuscript sources.
- `manuscript_confirmatory_template.tex`: prospective official-API manuscript
  with fail-closed result placeholders. It must not be submitted as a completed
  experiment until the verified campaign analysis populates every placeholder.
- `MANUAL_OFFICIAL_API_EXECUTION_PLAN.md`: author-run checklist for the remaining
  provider observations, external registration, independent commitments,
  A003, schedule, 720-cell campaign, identity revalidation, and analysis. It is
  a plan, not evidence that any listed step has occurred.
- `q3_confirmatory_protocol.json`, `q3_tasks.json`, and
  `q3_oracle_manifest.json`: the frozen V1-only next-stage design and hidden
  confirmation policy. Deprecated V2 code and evidence are out of scope.
- `q3_analysis_plan.json`, `q3_official_api_analysis_addendum_002.json`, and
  `q3_task_semantic_rubric.json`: the frozen ITT estimand, task-cluster
  bootstrap, gatekeeping/Holm rules, subgroup descriptions, and independent
  semantic-review rubric.
- `q3_official_api_amendment_002*.json`: immutable protocol and governance
  history for the official-provider design. `A002h` records that `A002g`
  contains unsupported credential-rotation claims, `A002i` remains
  inadmissible, and `A002j` preserves that correction. The post-`A002j`
  `A002k` attestation is the credential-governance predecessor and authorizes
  only authenticated catalog observations. `A002l` records the later local
  preregistration-bundle path-integrity correction, retains bundle 001 and
  rebuild 001b as inadmissible history, and requires numbered successor bundle
  002. Neither amendment unlocks A003, scheduling, or generation. No credential
  value is part of the research artifacts.

## Prospective official-API experiment

The confirmatory design is 2 official providers x 60 tasks x 2 replicates x 3
policy arms, for 720 ITT cells. It compares interface-only one shot,
contract-aware one shot, and bounded diagnostic repair. Profitability,
investment suitability, and general model superiority are not endpoints.

The formal toolchain is:

- `tools/paper_official_api_formal.py`: post-A003 schedule derivation, unified
  generation, bounded repair, persistent transport pauses, explicit deviation
  freeze, 720-cell barrier, custodian release, task-aware hidden confirmation,
  and recursive evidence.
- `tools/paper_q3_official_analysis.py`: reconstructs a complete campaign from
  retained evidence, directly replays the external-registration metadata,
  archive re-download, frozen-source coverage, and registration/A003/campaign
  time order, and alone may issue a confirmatory report. Its integrated mode
  revalidates a campaign root while accepting reviewed semantic fields; a bare
  input file produces descriptive, non-confirmatory output.
- `tools/paper_q3_blinded_review.py`: exports provider/arm-hidden review items,
  freezes two independent first passes, and retains adjudication provenance.
- `tools/paper_q3_preregistration_bundle.py`: builds and verifies a
  deterministic allowlisted ZIP and accepts only an OSF Registration or a
  published Zenodo record with an independently downloaded matching archive.

Formal generation remains locked. A002k completed the credential-governance
predecessor condition and authorized authenticated catalog observations. The
retained dated Qwen and DeepSeek pre-schedule catalogs now pass the local
two-provider catalog-pair gate. A002l makes both the historical 28-entry bundle
001 and pre-amendment corrected rebuild 001b inadmissible for registration,
A003, scheduling, generation, or inference. The numbered 29-entry successor
bundle 002 includes A002l and has been built and source-rebuild verified, with
design fingerprint
`32052ccd4ba6ba420676b4933b0888af522ec2a94808523b0def6302c79603aa`
and ZIP SHA-256
`ad3a51cb6d37194416e704d7db638e082a3c06405ca87f9f16370a9484aa753b`.
This numbered local successor is not an external registration or timestamp.
Before A003 can exist, the study still needs an externally timestamped
registration of that exact successor bundle with an
independently re-downloaded matching archive, a genuinely independent
hidden-fixture custodian, and two genuinely independent qualified reviewers.
These human/external facts must not be synthesized by an agent.

Formal evidence writers reject detectable symbolic-link, junction, or reparse-
point components in evidence paths. Campaign execution requires an ordinary
local evidence root and an exclusive trusted local writer; repeated path checks
do not claim to defeat hostile concurrent directory replacement by another
local process.

At the current checkpoint, the workspace contains zero formal official-provider
generation attempts. Excluded pilots remain historical, immutable, and outside
the confirmatory denominator. The provider result fields remain explicit
`pending` placeholders; the author-run sequence is recorded in
`MANUAL_OFFICIAL_API_EXECUTION_PLAN.md`. The retained DeepSeek pre-schedule
catalog and the retained Qwen pre-schedule catalog should be validated locally
rather than requested again. Both required post-campaign observations remain
future network steps governed by that plan and cannot occur before generation.

Re-run the deterministic evidence and analysis:

```powershell
python tools\paper_control_plane_benchmark.py --output paper\control_plane\evidence\control_plane_benchmark.json
python tools\paper_codex_analysis.py --json-out paper\control_plane\evidence\llm_conformance_analysis.json
python tools\export_llm_conformance_sources.py
python tools\paper_natural_corpus_audit.py
python tools\paper_research_governance_simulation.py --output paper\control_plane\evidence\research_governance_simulation.json
python -m pytest tests\test_paper_official_api_formal.py tests\test_paper_q3_official_analysis.py tests\test_paper_q3_blinded_review.py tests\test_paper_q3_preregistration_bundle.py -q
python -m pytest tests\test_paper_runtime_oracle.py tests\test_paper_natural_corpus_audit.py tests\test_export_llm_conformance_sources.py tests\test_export_paper_review_bundle.py tests\test_paper_control_plane_benchmark.py tests\test_paper_codex_analysis.py tests\test_paper_codex_conformance.py tests\test_strategy_backtest_smoke_tool.py tests\test_paper_research_governance_simulation.py -q
python tools\export_paper_review_bundle.py --refresh-artifact-manifest --repo-root . --output-dir output\paper_review_bundle --zip-path output\paper_review_bundle.zip
```

The explicit manifest-refresh flag is appropriate only after intentionally
rebuilding the manuscript or evidence; ordinary exports fail closed when the
allowlisted files no longer match the frozen manifest. Raw event streams and
result envelopes remain below the ignored `output/paper_control_plane/` tree.
The committed extracted-source corpus lets a full repository checkout rerun
the exact-source audit without those raw envelopes. Re-running the 120 remote
calls requires the same Codex CLI-compatible custom provider and consumes
provider quota; it is not part of the default reproduction command.
Credentials, provider URLs, and raw authentication failures must not be copied
into a review artifact.

The next-stage tooling enforces diagnostic/confirmation phase separation,
immutable confirmation claims, complete request accounting, and independent
review provenance. No Q3 schedule, 720-cell campaign, external registration,
custodian release, or confirmatory treatment effect is currently represented
as completed.
