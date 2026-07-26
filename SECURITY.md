# Security Policy

## Supported Versions

The public package is currently `0.1.0a1`. Security fixes are applied to the
latest alpha branch only until a stable release line exists.

## Reporting A Vulnerability

Do not open a public issue for credential leaks, arbitrary code execution,
path traversal, unsafe deserialization, or dependency compromise.

Report privately to the repository maintainer with:

- A short description of the issue.
- A minimal reproduction or affected file path.
- Any known exploit preconditions.
- Whether credentials, private data, or generated artifacts are involved.

The maintainer should acknowledge critical reports within 48 hours when the
project is public. Until then, treat this file as the disclosure process for
private alpha review.

## Scope

In scope:

- The `src/jshs/` public package.
- Public examples and sample data.
- Release packaging metadata.
- Full-workspace Web authentication, sensitive maintenance endpoints, strategy
  upload boundaries, and dependency compromise reports. Uploaded strategies
  are trusted administrator code, not sandboxed content; reports that cross
  this documented trust boundary are still in scope when they bypass auth or
  affect other tenants/data unexpectedly.

Before promoting a public release candidate, run:

```powershell
python tools\audit_public_hygiene.py
python tools\check_release_artifacts.py dist_public
```

Out of scope for public security support:

- Local private configs such as `config/config.local.ini`.
- Ignored output directories.
- Internal research or experimental engine directories that are not part of a
  public release artifact.
