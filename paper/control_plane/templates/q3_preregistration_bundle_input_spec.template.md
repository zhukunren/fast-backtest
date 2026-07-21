# Q3 preregistration bundle input template

This is a local, non-evidentiary build template. It is not an external
registration, a timestamp, a receipt, or authorization to begin formal model
generation. The adjacent JSON deliberately uses the production input-spec
schema, which does not allow a `template_only` field.

The template covers every source currently named by
`PREREGISTERED_BINDING_TRANSFORMS` in `tools/paper_official_api_formal.py`, plus
the final excluded Qwen and DeepSeek pilot summaries through public
projections. This includes the formal runner's directly called local adapter
and preregistration verifier, together with their tests. A focused test checks
that coverage against the live constants.

The predecessor entry points to `q3_official_api_amendment_002k.json`. A002k
preserves the inadmissible A002i record and the A002j audit correction, then
binds the explicit post-A002j credential-rotation confirmation. It authorizes
authenticated catalog observations only; formal generation remains locked.

Do not build or upload the evidentiary archive until the implementation and
tests are frozen and both provider catalogs have been refreshed under A002k.
The catalog collector and its offline tests are included as frozen sources.
The adjacent JSON binds the retained dated DeepSeek and Qwen observations at
`deepseek_official_catalog_20260720.json` and
`qwen_official_catalog_20260721.json`. Revalidate both immutable artifacts and
their exact formal-runner bindings before computing a fingerprint; do not
replace either observation in place.
If a source path changes, update this template before the
external registration. The design fingerprint is computed from the exact
source bytes at build time; this template does not contain or predeclare that
fingerprint.

The `raw` transform copies bytes verbatim. The current bundle builder applies
credential and absolute-path checks to public projections, not to raw entries.
Every raw source therefore requires a separate secret and private-path audit
before any public upload. Never add environment files, API response bodies,
request headers, private reviewer identity material, or hidden confirmation
fixtures to this allowlist.

Read-only local validation:

```powershell
python tools\paper_q3_preregistration_bundle.py fingerprint `
  --source-root . `
  --spec paper\control_plane\templates\q3_preregistration_bundle_input_spec.template.json
```

After the final freeze, the local deterministic archive and sidecar are built
and source-rebuild verified with:

```powershell
python tools\paper_q3_preregistration_bundle.py build `
  --source-root . `
  --spec paper\control_plane\templates\q3_preregistration_bundle_input_spec.template.json `
  --archive paper\control_plane\q3_official_api_preregistration_bundle.zip `
  --record paper\control_plane\q3_official_api_preregistration_bundle.json

python tools\paper_q3_preregistration_bundle.py verify `
  --archive paper\control_plane\q3_official_api_preregistration_bundle.zip `
  --record paper\control_plane\q3_official_api_preregistration_bundle.json `
  --source-root . `
  --spec paper\control_plane\templates\q3_preregistration_bundle_input_spec.template.json
```

Those commands still do not create external evidence. A real OSF Registration
or published Zenodo record, its official metadata response, and an independently
downloaded archive are required before `verify-registration` can succeed.
