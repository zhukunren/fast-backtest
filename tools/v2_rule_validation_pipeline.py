"""One-shot validation pipeline for Engine V2 rule modules."""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
ENGINE_V2_SRC = ROOT / "projects" / "engine_v2" / "src"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ENGINE_V2_SRC) not in sys.path:
    sys.path.insert(0, str(ENGINE_V2_SRC))

from tools.v2_acceptance_support import (  # noqa: E402
    DEFAULT_STRATEGY,
    iso_now,
    json_safe,
    parse_engines,
    parse_windows,
    redact_sensitive_text,
    write_json,
)
from tools.v2_real_acceptance_matrix import (  # noqa: E402
    matrix_exit_code,
    run_matrix as run_real_acceptance_matrix,
)
from tools.v2_rule_acceptance_matrix import run_rule_profile_smoke  # noqa: E402


DEFAULT_REAL_WINDOWS: tuple[tuple[str, str], ...] = (("20250401", "20250430"),)


def run_validation_pipeline(
    *,
    rule_module: str = "",
    request: str = "",
    request_file: Path | None = None,
    name: str = "ai_v2_rule",
    output_rule: Path | None = None,
    template_id: str = "cn_a_share_cash_v1",
    strategy: str = DEFAULT_STRATEGY,
    real_windows: tuple[tuple[str, str], ...] = DEFAULT_REAL_WINDOWS,
    real_engines: tuple[str, ...] = ("v2",),
    real_output_dir: Path | None = None,
    real_json_out: Path | None = None,
    skip_real: bool = False,
    verbose_real: bool = False,
) -> dict[str, Any]:
    """Validate an existing or generated V2 rule module end to end."""

    resolved = _resolve_rule_source(
        rule_module=rule_module,
        request=request,
        request_file=request_file,
        name=name,
        output_rule=output_rule,
        template_id=template_id,
    )
    rule_reference = str(resolved["rule_reference"])
    profile = resolved["profile"]

    phases: dict[str, Any] = {}
    artifacts: dict[str, Any] = {}
    if resolved.get("rule_module_path"):
        artifacts["rule_module_path"] = str(resolved["rule_module_path"])

    synthetic = run_rule_profile_smoke(
        profile,
        case_id="pipeline_rule_profile",
        rule_reference=rule_reference,
    )
    phases["synthetic_smoke"] = {
        "status": "completed",
        "summary": {
            "orders": int(synthetic["order_count"]),
            "fills": int(synthetic["fill_count"]),
            "rejections": int(synthetic["rejection_count"]),
        },
        "record": json_safe(synthetic),
    }

    real_status = "skipped"
    if skip_real:
        phases["real_acceptance"] = {"status": "skipped"}
    else:
        output_dir = Path(real_output_dir) if real_output_dir is not None else _default_real_output_dir(name=name)
        report_path = Path(real_json_out) if real_json_out is not None else output_dir / "v2_real_acceptance_matrix.json"
        real_payload = run_real_acceptance_matrix(
            strategy=str(strategy),
            windows=real_windows,
            engines=real_engines,
            output_dir=output_dir,
            verbose=bool(verbose_real),
            net_value_tolerance=1e-6,
            max_drawdown_tolerance=1e-6,
            trade_count_tolerance=0.0,
            v2_rule_module=rule_reference,
        )
        write_json(report_path, real_payload)
        real_exit_code = matrix_exit_code(real_payload["summary"])
        real_status = "completed" if real_exit_code == 0 else "failed"
        artifacts["real_acceptance_report_path"] = str(report_path)
        phases["real_acceptance"] = {
            "status": real_status,
            "exit_code": int(real_exit_code),
            "report_path": str(report_path),
            "summary": json_safe(real_payload["summary"]),
        }

    status = "completed" if real_status in {"completed", "skipped"} else "failed"
    return {
        "artifact_type": "v2_rule_validation_pipeline",
        "schema_version": 1,
        "generated_at": iso_now(),
        "status": status,
        "rule_reference": rule_reference,
        "rule_source": json_safe(resolved["rule_source"]),
        "strategy": str(strategy),
        "real_engines": list(real_engines),
        "real_windows": [{"start_time": start, "end_time": end} for start, end in real_windows],
        "phases": phases,
        "artifacts": artifacts,
    }


def _resolve_rule_source(
    *,
    rule_module: str,
    request: str,
    request_file: Path | None,
    name: str,
    output_rule: Path | None,
    template_id: str,
) -> dict[str, Any]:
    reference = str(rule_module or "").strip()
    request_text = _resolve_request_text(request=request, request_file=request_file)
    if bool(reference) == bool(request_text):
        raise ValueError("Provide exactly one of --rule-module or --request/--request-file.")
    if reference:
        from app.engine_v2_rule_loader import load_engine_v2_rule_profile

        profile = load_engine_v2_rule_profile(reference, repo_root=ROOT)
        return {
            "profile": profile,
            "rule_reference": reference,
            "rule_module_path": reference if reference.endswith(".py") else "",
            "rule_source": {"mode": "existing_module", "rule_module": reference},
        }
    return _generate_rule_module(
        request=request_text,
        name=name,
        output_rule=output_rule,
        template_id=template_id,
    )


def _generate_rule_module(
    *,
    request: str,
    name: str,
    output_rule: Path | None,
    template_id: str,
) -> dict[str, Any]:
    from ai.client_factory import build_llm_client
    from ai.path_utils import sanitize_strategy_name
    from ai.v2_rule_generator import V2RuleGenerator, write_rule_module
    from config import get_config

    cfg = get_config()
    client = build_llm_client(cfg.ai)
    safe_name = sanitize_strategy_name(name, default="ai_v2_rule")
    target = Path(output_rule) if output_rule is not None else Path(cfg.ai.output_dir) / "v2_rules" / f"{safe_name}.py"
    generator = V2RuleGenerator(
        client,
        repo_root=cfg.paths.repo_root,
        temperature=cfg.ai.temperature,
        max_tokens=cfg.ai.max_tokens,
    )
    result = generator.generate(request, template_id=template_id, owner="v2_rule_validation_pipeline")
    written = write_rule_module(result["approved_profile"], target)
    rule_reference = _path_to_module(written) or str(written)
    return {
        "profile": result["approved_profile"],
        "rule_reference": rule_reference,
        "rule_module_path": str(written),
        "rule_source": {
            "mode": "generated",
            "request": request,
            "template_id": template_id,
            "overrides": json_safe(result["overrides"]),
        },
    }


def _resolve_request_text(*, request: str, request_file: Path | None) -> str:
    inline = str(request or "").strip()
    if inline and request_file is not None:
        raise ValueError("Use either --request or --request-file, not both.")
    if inline:
        return inline
    if request_file is not None:
        return Path(request_file).read_text(encoding="utf-8").strip()
    return ""


def _path_to_module(path: Path) -> str | None:
    try:
        rel = Path(path).resolve().relative_to(ROOT.resolve())
    except ValueError:
        return None
    if rel.suffix != ".py":
        return None
    parts = rel.with_suffix("").parts
    if not all(str(part).isidentifier() for part in parts):
        return None
    return ".".join(parts)


def _default_real_output_dir(*, name: str) -> Path:
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in str(name or "v2_rule")).strip("._-")
    return ROOT / "output" / "tools" / "v2_rule_validation" / (safe or "v2_rule") / "real_acceptance"


def _parse_real_windows(raw_windows: list[str]) -> tuple[tuple[str, str], ...]:
    if not raw_windows:
        return DEFAULT_REAL_WINDOWS
    return parse_windows(raw_windows)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate an Engine V2 rule module with synthetic and real-data gates.")
    parser.add_argument("--rule-module", default="", help="Existing V2 rule module name or repo-local .py path.")
    parser.add_argument("--request", default="", help="Natural-language rule request used to generate a V2 rule module.")
    parser.add_argument("--request-file", type=Path, default=None, help="Read the natural-language rule request from a file.")
    parser.add_argument("--name", default="ai_v2_rule", help="Name hint for generated rule artifacts.")
    parser.add_argument("--output-rule", type=Path, default=None, help="Output path for generated rule module.")
    parser.add_argument("--template-id", default="cn_a_share_cash_v1", help="Base V2 rule template id for generation.")
    parser.add_argument("--strategy", default=DEFAULT_STRATEGY, help="Signal strategy used for the real-data acceptance step.")
    parser.add_argument("--window", action="append", default=[], help="Real acceptance window in YYYYMMDD:YYYYMMDD form.")
    parser.add_argument("--real-engines", default="v2", help="Real acceptance engines, usually v2 or v2,v1.")
    parser.add_argument("--real-output-dir", type=Path, default=None, help="Output dir for real acceptance artifacts.")
    parser.add_argument("--real-json-out", type=Path, default=None, help="JSON report path for the real acceptance matrix.")
    parser.add_argument("--skip-real", action="store_true", help="Run only the synthetic rule smoke.")
    parser.add_argument("--verbose-real", action="store_true", help="Allow underlying real acceptance session output.")
    parser.add_argument(
        "--json-out",
        type=Path,
        default=ROOT / "output" / "tools" / "v2_rule_validation" / "pipeline.json",
        help="Path for this pipeline summary JSON.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        payload = run_validation_pipeline(
            rule_module=str(args.rule_module or ""),
            request=str(args.request or ""),
            request_file=args.request_file,
            name=str(args.name or "ai_v2_rule"),
            output_rule=args.output_rule,
            template_id=str(args.template_id or "cn_a_share_cash_v1"),
            strategy=str(args.strategy or DEFAULT_STRATEGY),
            real_windows=_parse_real_windows(args.window),
            real_engines=parse_engines(args.real_engines),
            real_output_dir=args.real_output_dir,
            real_json_out=args.real_json_out,
            skip_real=bool(args.skip_real),
            verbose_real=bool(args.verbose_real),
        )
    except Exception as exc:
        payload = {
            "artifact_type": "v2_rule_validation_pipeline",
            "schema_version": 1,
            "generated_at": iso_now(),
            "status": "failed",
            "error_type": type(exc).__name__,
            "error": redact_sensitive_text(str(exc)),
            "traceback_tail": redact_sensitive_text("\n".join(traceback.format_exc().splitlines()[-40:])),
        }
        write_json(Path(args.json_out), payload)
        print(f"[v2-rule-validation] failed report={args.json_out}")
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}, ensure_ascii=True, sort_keys=True))
        return 1

    write_json(Path(args.json_out), payload)
    print(f"[v2-rule-validation] report={args.json_out}")
    print(json.dumps({"status": payload["status"]}, ensure_ascii=True, sort_keys=True))
    return 0 if payload["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["run_validation_pipeline"]
