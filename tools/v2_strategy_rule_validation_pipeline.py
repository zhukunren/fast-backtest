"""One-shot validation pipeline for V2-native signal strategy plus RuleProfile."""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.v2_acceptance_support import iso_now, json_safe, parse_engines, parse_windows, write_json  # noqa: E402
from tools.v2_native_rule_combo_matrix import run_combo_matrix, matrix_exit_code_for_combo  # noqa: E402
from tools.v2_rule_validation_pipeline import run_validation_pipeline as run_rule_validation_pipeline  # noqa: E402
from tools.v2_signal_acceptance_matrix import run_signal_acceptance_matrix, matrix_exit_code as signal_exit_code  # noqa: E402


DEFAULT_SIGNAL_STRATEGY = "strategies.templates.v2_panel_strategy_template"
DEFAULT_RULE_MODULE = "strategies.templates.v2_rule_template"
DEFAULT_WINDOWS = (("20250401", "20250430"),)
DEFAULT_OUTPUT_DIR = ROOT / "output" / "tools" / "v2_strategy_rule_validation"
DEFAULT_JSON_OUT = DEFAULT_OUTPUT_DIR / "pipeline.json"


def run_strategy_rule_validation_pipeline(
    *,
    signal_strategy: str = DEFAULT_SIGNAL_STRATEGY,
    signal_request: str = "",
    signal_request_file: Path | None = None,
    output_signal: Path | None = None,
    rule_module: str = DEFAULT_RULE_MODULE,
    rule_request: str = "",
    rule_request_file: Path | None = None,
    output_rule: Path | None = None,
    name: str = "ai_v2_strategy_rule",
    rule_template_id: str = "cn_a_share_cash_v1",
    windows: tuple[tuple[str, str], ...] = DEFAULT_WINDOWS,
    engines: tuple[str, ...] = ("v2",),
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    skip_real: bool = False,
    verbose_real: bool = False,
) -> dict[str, Any]:
    output_dir = Path(output_dir)
    phases: dict[str, Any] = {}
    artifacts: dict[str, Any] = {}

    signal_resolved = _resolve_signal_source(
        signal_strategy=signal_strategy,
        signal_request=signal_request,
        signal_request_file=signal_request_file,
        output_signal=output_signal,
        name=name,
    )
    strategy_reference = str(signal_resolved["strategy_reference"])
    artifacts.update(signal_resolved.get("artifacts", {}))

    signal_payload = run_signal_acceptance_matrix(strategy=strategy_reference)
    signal_exit = signal_exit_code(signal_payload["summary"])
    phases["signal_synthetic_acceptance"] = {
        "status": "completed" if signal_exit == 0 else "failed",
        "exit_code": int(signal_exit),
        "summary": json_safe(signal_payload["summary"]),
        "record": json_safe(signal_payload),
    }

    rule_resolved = _resolve_rule_source(
        rule_module=rule_module,
        rule_request=rule_request,
        rule_request_file=rule_request_file,
        output_rule=output_rule,
        name=name,
        template_id=rule_template_id,
    )
    rule_reference = str(rule_resolved["rule_reference"])
    artifacts.update(rule_resolved.get("artifacts", {}))

    rule_payload = run_rule_validation_pipeline(
        rule_module=rule_reference,
        request="",
        request_file=None,
        name=name,
        output_rule=None,
        template_id=rule_template_id,
        strategy=strategy_reference,
        real_windows=windows,
        real_engines=engines,
        real_output_dir=output_dir / "rule_real_acceptance",
        real_json_out=output_dir / "rule_real_acceptance.json",
        skip_real=True,
        verbose_real=verbose_real,
    )
    phases["rule_synthetic_acceptance"] = {
        "status": rule_payload["status"],
        "summary": json_safe(rule_payload["phases"]["synthetic_smoke"]["summary"]),
        "record": json_safe(rule_payload),
    }

    if skip_real:
        phases["real_combo_acceptance"] = {"status": "skipped"}
    else:
        combo_payload = run_combo_matrix(
            strategy=strategy_reference,
            rule_modules=(rule_reference,),
            windows=windows,
            output_dir=output_dir / "combo_runs",
            engines=engines,
            verbose=verbose_real,
        )
        combo_exit = matrix_exit_code_for_combo(combo_payload["summary"])
        combo_report = output_dir / "combo_matrix.json"
        write_json(combo_report, json_safe(combo_payload))
        artifacts["combo_matrix_report_path"] = str(combo_report)
        phases["real_combo_acceptance"] = {
            "status": "completed" if combo_exit == 0 else "failed",
            "exit_code": int(combo_exit),
            "summary": json_safe(combo_payload["summary"]),
            "report_path": str(combo_report),
        }

    status = "completed"
    for phase in phases.values():
        if phase.get("status") == "failed":
            status = "failed"
            break

    return {
        "artifact_type": "v2_strategy_rule_validation_pipeline",
        "schema_version": 1,
        "generated_at": iso_now(),
        "status": status,
        "strategy_reference": strategy_reference,
        "rule_reference": rule_reference,
        "windows": [{"start_time": start, "end_time": end} for start, end in windows],
        "engines": list(engines),
        "signal_source": json_safe(signal_resolved["source"]),
        "rule_source": json_safe(rule_resolved["source"]),
        "phases": phases,
        "artifacts": artifacts,
    }


def _resolve_signal_source(
    *,
    signal_strategy: str,
    signal_request: str,
    signal_request_file: Path | None,
    output_signal: Path | None,
    name: str,
) -> dict[str, Any]:
    request_text = _resolve_request_text(request=signal_request, request_file=signal_request_file)
    if request_text:
        from ai.client_factory import build_llm_client
        from ai.path_utils import sanitize_strategy_name
        from ai.v2_signal_generator import V2SignalGenerator, write_signal_module
        from config import get_config

        cfg = get_config()
        client = build_llm_client(cfg.ai)
        safe_name = sanitize_strategy_name(name, default="ai_v2_signal_strategy")
        target = (
            Path(output_signal)
            if output_signal is not None
            else Path(cfg.ai.output_dir) / "v2_signals" / f"{safe_name}.py"
        )
        generator = V2SignalGenerator(client, temperature=cfg.ai.temperature, max_tokens=cfg.ai.max_tokens)
        result = generator.generate(request_text, name=safe_name)
        written = write_signal_module(result["code"], target)
        reference = _path_to_module(written) or str(written)
        return {
            "strategy_reference": reference,
            "source": {"mode": "generated", "request": request_text},
            "artifacts": {"signal_module_path": str(written)},
        }
    return {
        "strategy_reference": str(signal_strategy or DEFAULT_SIGNAL_STRATEGY),
        "source": {"mode": "existing_module", "strategy": str(signal_strategy or DEFAULT_SIGNAL_STRATEGY)},
        "artifacts": {},
    }


def _resolve_rule_source(
    *,
    rule_module: str,
    rule_request: str,
    rule_request_file: Path | None,
    output_rule: Path | None,
    name: str,
    template_id: str,
) -> dict[str, Any]:
    request_text = _resolve_request_text(request=rule_request, request_file=rule_request_file)
    if request_text:
        generated = run_rule_validation_pipeline(
            rule_module="",
            request=request_text,
            request_file=None,
            name=name,
            output_rule=output_rule,
            template_id=template_id,
            skip_real=True,
        )
        return {
            "rule_reference": generated["rule_reference"],
            "source": generated["rule_source"],
            "artifacts": {
                key: value
                for key, value in generated.get("artifacts", {}).items()
                if key == "rule_module_path"
            },
        }
    return {
        "rule_reference": str(rule_module or DEFAULT_RULE_MODULE),
        "source": {"mode": "existing_module", "rule_module": str(rule_module or DEFAULT_RULE_MODULE)},
        "artifacts": {},
    }


def _resolve_request_text(*, request: str, request_file: Path | None) -> str:
    inline = str(request or "").strip()
    if inline and request_file is not None:
        raise ValueError("Use either inline request or request file, not both.")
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


def _parse_windows(raw_windows: list[str]) -> tuple[tuple[str, str], ...]:
    return parse_windows(raw_windows) if raw_windows else DEFAULT_WINDOWS


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate a V2-native signal strategy plus V2 rule profile.")
    parser.add_argument("--signal-strategy", default=DEFAULT_SIGNAL_STRATEGY, help="Existing V2 signal strategy.")
    parser.add_argument("--signal-request", default="", help="Natural-language request for generated signal strategy.")
    parser.add_argument("--signal-request-file", type=Path, default=None)
    parser.add_argument("--output-signal", type=Path, default=None)
    parser.add_argument("--rule-module", default=DEFAULT_RULE_MODULE, help="Existing V2 rule module.")
    parser.add_argument("--rule-request", default="", help="Natural-language request for generated rule profile.")
    parser.add_argument("--rule-request-file", type=Path, default=None)
    parser.add_argument("--output-rule", type=Path, default=None)
    parser.add_argument("--name", default="ai_v2_strategy_rule", help="Name hint for generated artifacts.")
    parser.add_argument("--rule-template-id", default="cn_a_share_cash_v1")
    parser.add_argument("--window", action="append", default=[], help="Real combo window in YYYYMMDD:YYYYMMDD form.")
    parser.add_argument("--engines", default="v2", help="Real combo engines.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--skip-real", action="store_true")
    parser.add_argument("--verbose-real", action="store_true")
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON_OUT)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        payload = run_strategy_rule_validation_pipeline(
            signal_strategy=str(args.signal_strategy or DEFAULT_SIGNAL_STRATEGY),
            signal_request=str(args.signal_request or ""),
            signal_request_file=args.signal_request_file,
            output_signal=args.output_signal,
            rule_module=str(args.rule_module or DEFAULT_RULE_MODULE),
            rule_request=str(args.rule_request or ""),
            rule_request_file=args.rule_request_file,
            output_rule=args.output_rule,
            name=str(args.name or "ai_v2_strategy_rule"),
            rule_template_id=str(args.rule_template_id or "cn_a_share_cash_v1"),
            windows=_parse_windows(args.window),
            engines=parse_engines(args.engines),
            output_dir=Path(args.output_dir),
            skip_real=bool(args.skip_real),
            verbose_real=bool(args.verbose_real),
        )
    except Exception as exc:
        payload = {
            "artifact_type": "v2_strategy_rule_validation_pipeline",
            "schema_version": 1,
            "generated_at": iso_now(),
            "status": "failed",
            "error_type": type(exc).__name__,
            "error": str(exc),
            "traceback_tail": "\n".join(traceback.format_exc().splitlines()[-40:]),
        }
        write_json(Path(args.json_out), json_safe(payload))
        print(f"[v2-strategy-rule-validation] failed report={args.json_out}")
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}, ensure_ascii=True, sort_keys=True))
        return 1

    write_json(Path(args.json_out), json_safe(payload))
    print(f"[v2-strategy-rule-validation] report={args.json_out}")
    print(json.dumps({"status": payload["status"]}, ensure_ascii=True, sort_keys=True))
    return 0 if payload["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["run_strategy_rule_validation_pipeline"]
