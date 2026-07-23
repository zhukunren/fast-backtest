# Manual Official-API Experiment Execution Plan

Status: prospective author-run checklist; not execution evidence.

This plan covers the work intentionally left unexecuted in the manuscript
snapshot. It does not authorize a provider call, attest that an external or
human step occurred, create A003, or populate a result. Qwen and DeepSeek
formal-generation results remain `pending` until the complete evidence chain
passes the repository validators.

## Current checkpoint

| Item | Current state | Next actor |
| --- | --- | --- |
| A002k | Self-hash locally verified; immutable credential-governance predecessor | Author preserves byte for byte |
| A002l | Self-hash locally verified; immutable path-integrity correction | Author rechecks before registration |
| DeepSeek pre-schedule catalog | Retained and locally validated | Do not repeat this request |
| Qwen pre-schedule catalog | Retained and locally validated | Do not repeat this request |
| Two-provider catalog pair | Complete for the pre-schedule gate | Revalidate against bundle 002 before external registration and A003 admission |
| Historical bundle 001 / rebuild 001b | Retained; inadmissible under A002l | Never register, rename as successor, or use for A003/inference |
| Numbered successor bundle 002 | 29 entries; built locally; source-rebuild verified; not externally registered | Author registers this exact ZIP and obtains an independent re-download |
| OSF Registration or published Zenodo record | Missing | Author creates and independently re-downloads it |
| Independent custodian commitment | Missing | Real independent custodian |
| Two independent reviewer commitments | Missing | Two real qualified reviewers |
| A003 and deterministic schedule | Missing | Author freezes after all prerequisites |
| 720-cell formal campaign | Not run | Author runs after A003 admission |
| Post-campaign provider catalogs | Not run | Author runs before terminal-index release |
| Statistics and manuscript results | Pending | Analyzer output, then author verification |

The current numbered successor bundle contains 29 allowlisted entries. Its design
fingerprint is
`32052ccd4ba6ba420676b4933b0888af522ec2a94808523b0def6302c79603aa`,
and the ZIP SHA-256 is
`ad3a51cb6d37194416e704d7db638e082a3c06405ca87f9f16370a9484aa753b`.
These local hashes are consistency evidence only, not an external timestamp.

## Non-negotiable rules

1. Never print, persist, compare, or hash a credential value. Only environment
   variable names may appear in commands or evidence.
2. Qwen uses `DASHSCOPE_API_KEY`; `QWEN_API_KEY` is not an alias. DeepSeek uses
   `DEEPSEEK_API_KEY`.
   The immutable excluded Qwen pilot records the legacy name `QWEN_API_KEY`
   as historical metadata only. The validator may recognize that exact bound
   record, but no current catalog or generation path resolves or accepts it.
3. Excluded pilots never enter the formal denominator. No formal cell may be
   generated before A003 and its derived schedule exist.
4. Do not edit A002k or A002l. A003 must be a new successor with real bindings
   and its own self-hash. Historical bundle 001 and rebuild 001b remain
   inadmissible and must not be promoted by renaming.
5. Do not type estimates into the manuscript. Populate result macros only from
   a validated, self-hashed analysis reconstructed from the campaign tree.
6. Use an ordinary local evidence root whose existing path components are not
   symbolic links, junctions, or reparse points, and give the runner exclusive
   write access for the campaign. The runner repeatedly checks path components
   and fails closed on detectable redirection, but path-based operating-system
   calls are not a security boundary against a hostile concurrent local process
   that swaps directories between checks.

## 0. Verify the offline command surface

The repository now exposes and tests both campaign-time offline transitions
that were previously missing from the CLI: `--phase deviations` freezes an
explicit strict declaration without resolving provider credentials, and
`--reviewed-input` combines semantic-enriched input with full campaign-root
revalidation. Re-run the focused formal and analyzer tests before verifying
numbered successor bundle 002 and initiating external registration. Do not
substitute an improvised campaign-time
one-liner for either command.

## 1. Refresh the author process environment

Completely restart the terminal or host process used for the experiment. Check
variable-name visibility without reading either value:

```powershell
Test-Path Env:DASHSCOPE_API_KEY
Test-Path Env:DEEPSEEK_API_KEY
```

Both checks must return `True`. `False` is a local process-environment failure
and stops the workflow before any network request.

## 2. Revalidate the completed pre-schedule catalog pair

Do not repeat either retained pre-schedule request. Validate both immutable
dated artifacts offline:

```powershell
python -m pytest tests\test_paper_provider_catalog_snapshot.py `
  tests\test_paper_official_api_formal.py -q
```

The formal runner and preregistration input spec must bind exactly
`deepseek_official_catalog_20260720.json` and
`qwen_official_catalog_20260721.json`. Any hash, self-hash, authorization,
selected-model, request-time, or collector-contract mismatch leaves the gate
closed and must not be repaired by replacing an observation in place.

## 3. Verify and externally register the exact design

Numbered successor bundle 002 is already built and must be preserved byte for
byte. Do not rerun `build` against its archive or record paths. After reviewing
every paper-scope diff, run the focused tests, static checks, and required
performance smoke test. Then verify the existing successor against the numbered
input specification:

```powershell
python tools\paper_q3_preregistration_bundle.py verify `
  --archive paper\control_plane\q3_official_api_preregistration_bundle_002.zip `
  --record paper\control_plane\q3_official_api_preregistration_bundle_002.json `
  --source-root . `
  --spec paper\control_plane\templates\q3_preregistration_bundle_input_spec_002.template.json
```

If verification fails because any bound source changed, stop. Record a new
immutable amendment and build a newly numbered successor at new paths; never
overwrite bundle 002.

The author must create a real OSF Registration or published Zenodo record,
record its real identifier and timestamp using the repository template, obtain
an independently downloaded archive, and pass `verify-registration`. A local
ZIP, draft upload, invented identifier, or self-reported timestamp is not a
substitute.

## 4. Obtain real commitments and freeze A003

Before A003, obtain one real hidden-fixture custodian commitment and two real,
distinct, qualified semantic-reviewer commitments. Each must be prepared and
signed at the required time by the actual independent person. Use the intake
templates under `paper/control_plane/templates/`. Do not invent a name,
qualification, fingerprint, signature, timestamp, or independence statement.

Only after all prerequisites validate may the author create A003. It must bind
the exact source hashes, provider catalogs, external registration, custodian
and reviewer commitments, the identity-gate contract, and two distinct
provider-specific post-campaign catalog paths. It must attest that no formal
outcome or schedule was observed at freeze time. Validate A003 before deriving
the schedule.

## 5. Derive the schedule and run generation

Derive the deterministic schedule after A003 and before any formal request:

```powershell
python tools\paper_q3_experiment.py `
  --write-schedule `
  --amendment paper\control_plane\q3_official_api_amendment_003.json `
  --schedule paper\control_plane\q3_official_api_execution_schedule.json
```

Review the frozen manifest and budget, then start or resume the authorized
720-cell campaign:

```powershell
python tools\paper_official_api_formal.py `
  --phase generation `
  --execute-frozen-formal-campaign `
  --output-root output\paper_control_plane\q3_official_api_formal
```

This phase incurs provider usage. Do not change models, decoding settings,
code, tests, catalogs, A003, schedule, tasks, or oracles after the freeze. Stop
on a persistent pause or governance error and preserve written evidence.

## 6. Revalidate identity before the terminal index

After all generation stages are frozen, and before any terminal-index,
confirmation, or completion artifact exists, collect one post-campaign catalog
per provider. Both paths must exactly match the distinct paths frozen in A003:

```powershell
$campaignRoot = 'output\paper_control_plane\q3_official_api_formal'
$qwenPost = '<A003-frozen Qwen post-campaign catalog path>'
$deepseekPost = '<A003-frozen DeepSeek post-campaign catalog path>'

python tools\paper_provider_catalog_snapshot.py `
  --provider qwen_official `
  --observation-purpose post_campaign_identity_revalidation `
  --campaign-root $campaignRoot `
  --output $qwenPost

python tools\paper_provider_catalog_snapshot.py `
  --provider deepseek_official `
  --observation-purpose post_campaign_identity_revalidation `
  --campaign-root $campaignRoot `
  --output $deepseekPost

$deviationDeclaration = '<reviewed deviation declaration JSON path>'

python tools\paper_official_api_formal.py `
  --phase deviations `
  --output-root $campaignRoot `
  --deviation-declaration $deviationDeclaration

python tools\paper_official_api_formal.py `
  --phase terminal-index `
  --output-root $campaignRoot `
  --post-qwen-catalog $qwenPost `
  --post-deepseek-catalog $deepseekPost
```

The deviation declaration must be a strict JSON object with artifact type
`q3_official_api_campaign_deviation_declaration`, schema version 1, an explicit
Boolean `campaign_incomplete`, and arrays named `deviations` and
`interruption_intervals`. Record every actual event. Set
`campaign_incomplete` to `false` only after independently confirming the full
720-cell generation closure; the frozen output is write-once.

Alias drift, response-model mismatch, missing response IDs, interrupted
`system_fingerprint` coverage, or catalog drift closes confirmatory status.
The interrupted campaign remains retained non-confirmatory evidence, but the
campaign-root analyzer must reject it before constructing a report.

## 7. Release, review, analyze, and populate the paper

After the validated terminal barrier, the independent custodian may release
the committed hidden package. Run formal `confirmation` and then `finalize`
with the real release artifact and both post-campaign catalog paths. Export
blinded semantic-review material only through
`paper_q3_blinded_review.py`; retain two independent first passes before
adjudication. Missing semantic review is reported as not evaluated, not
imputed.

```powershell
$custodianRelease = '<real independently prepared custodian release path>'

python tools\paper_official_api_formal.py `
  --phase confirmation `
  --output-root $campaignRoot `
  --custodian-release $custodianRelease `
  --post-qwen-catalog $qwenPost `
  --post-deepseek-catalog $deepseekPost

python tools\paper_official_api_formal.py `
  --phase finalize `
  --output-root $campaignRoot `
  --custodian-release $custodianRelease `
  --post-qwen-catalog $qwenPost `
  --post-deepseek-catalog $deepseekPost
```

After applying the frozen semantic-review evidence to the normalized technical
input, reconstruct the final report in the integrated mode that revalidates the
complete campaign tree while consuming that reviewed input:

```powershell
python tools\paper_q3_official_analysis.py `
  --campaign-root output\paper_control_plane\q3_official_api_formal `
  --reviewed-input output\paper_control_plane\q3_review\reviewed_input.json `
  --normalized-output output\paper_control_plane\q3_official_api_normalized.json `
  --output output\paper_control_plane\q3_official_api_analysis.json
```

Confirmatory support requires a positive point estimate and a task-cluster
bootstrap 95% confidence-interval lower bound above zero for
`contract_bounded_repair - contract_one_shot`. The sign-flip result remains a
descriptive sensitivity analysis. Populate the manuscript only after the
author verifies every denominator, identity gate, deviation, semantic status,
and submission-metadata field.
