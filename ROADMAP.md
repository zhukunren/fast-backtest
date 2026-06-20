# Roadmap

## 0.1.0 Alpha

- Stabilize the `jshs` public API surface.
- Keep public contract tests for data, strategy, broker, and result schemas.
- Keep quickstart fully offline.
- Maintain release-surface auditing for package metadata, public docs, and built
  artifacts.
- Maintain release version consistency checks across package metadata,
  changelog, and tags.
- Maintain public candidate hygiene checks for secrets, private paths, and large
  files.
- Keep public package lint and type checks green in CI.
- Keep public package coverage above the CI threshold.
- Keep a generated public repository snapshot free of internal top-level
  directories.
- Keep the generated public repository snapshot independently installable and
  testable.
- Keep public sample data synthetic, small, and audited.
- Produce audited release-candidate artifacts from tag/manual workflows.
- Keep release promotion steps documented as an explicit checklist.
- Add CI for public package smoke tests and builds.
- Expand alpha public docs and keep three examples under test.
- Validate installed wheel behavior before release artifacts are promoted.

## 0.1.0 Beta

- Validate the three public examples against a larger sample dataset.
- Expand FAQ and troubleshooting docs from alpha feedback.
- Add notebook tutorial and richer result visualization.
- Validate wheel install in a clean environment with dependency resolution.

## 0.1.0

- Freeze the public API compatibility policy.
- Publish a clean `opensource-release` branch or standalone public repository.
- Complete secret scan, package audit, dependency audit, and license review.
- Add at least one reproducible benchmark and one end-to-end case study.

## Later

- Expand public engine coverage if it can be moved behind `jshs` without
  exposing internal root packages.
- Add optional adapters for databases and data vendors.
- Consider a separate Web package instead of mixing Web code into the core
  public package.
