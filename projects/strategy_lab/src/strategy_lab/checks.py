from __future__ import annotations

from pathlib import Path

from .source_owner import source_checks as source_checks


def check_program(source: Path, *, profile: Path | None = None, samples: int = 8) -> dict:
    issues = source_checks(source)
    if issues:
        return {"ok": False, "stage": "source", "issues": issues}
    from .engine import preflight_descriptor
    from .execution_adapters import ProbeBudgetExceeded, execution_adapter
    from .program import load_program

    program = load_program(source)
    adapter = execution_adapter(program)
    cfg = None
    if profile is not None:
        from .engine import load_profile

        cfg, _ = load_profile(profile, output_root=Path(source).resolve().parent / "output" / "check")
    indices = sorted({index * (program.capacity - 1) // max(1, samples - 1) for index in range(max(1, samples))})
    checked = []
    runtime_issues = []
    for index in indices:
        try:
            probe = adapter.probe(index)
        except ProbeBudgetExceeded as exc:
            runtime_issues.append({"code": "sample_budget", "proposal_index": index, "message": str(exc)})
            continue
        except ValueError as exc:
            runtime_issues.append({"code": "sample_compile", "proposal_index": index, "message": str(exc)})
            continue
        if probe is None:
            continue
        parameters, descriptor = probe.parameters, probe.descriptor
        try:
            preflight_descriptor(descriptor, cfg)
        except ValueError as exc:
            runtime_issues.append({"code": "runtime_preflight", "parameters": parameters, "message": str(exc)})
        checked.append(
            {
                "parameters": parameters,
                "logic_id": probe.logic_id,
                "contract_hash": descriptor.contract_hash,
                "plan_hash": descriptor.plan.plan_hash,
                "configured_capabilities": list(descriptor.requirements.capabilities),
                "cross_section_specs": [item.to_dict() for item in descriptor.advanced.cross_section_specs],
            }
        )
    report = {
        "ok": bool(checked) and not runtime_issues,
        "stage": "sample_budget"
        if any(i["code"] == "sample_budget" for i in runtime_issues)
        else "runtime_preflight"
        if runtime_issues
        else "compiled_samples",
        "issues": runtime_issues,
        "program": program.identity,
        "raw_capacity": program.capacity,
        "author_protocol": adapter.kind,
        "count_unit": adapter.count_unit,
        "sample_count": len(checked),
        "source_owner": program.source_sha256,
        "formula_shape_id": adapter.formula_shape_id,
        "declared_capabilities": sorted(set(program.spec.get("capabilities", [])), key=str.casefold),
        "formula_shape_scope": adapter.formula_shape_scope,
        "samples": checked,
        "scope": "direct source checks + sampled compilation; not all-candidate or financial/prefix validation",
    }
    if profile is not None:
        from .engine import capability_report

        capabilities = capability_report(program, cfg)
        report["capability_report"] = capabilities
        composition = capabilities["composition"] or {}
        if composition.get("unsupported") or composition.get("conflicts"):
            report["ok"] = False
    return report
