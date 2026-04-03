from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping

from config import AppConfig, apply_config_overrides
from core.run_metadata import create_run_id

from .backtest_session_service import BacktestSessionOutcome, run_backtest_session
from .diagnostics_service import BacktestDiagnosticsService


def _ensure_dict(value: Any, *, label: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise TypeError(f"{label} must be a mapping")
    return {str(key): raw for key, raw in value.items()}


def _slugify(value: str) -> str:
    text = str(value or "").strip()
    text = re.sub(r"[^0-9A-Za-z._-]+", "_", text)
    text = text.strip("._-")
    return text or "strategy"


def _serialize_dataclass(value: Any) -> Any:
    if hasattr(value, "__dataclass_fields__"):
        return asdict(value)
    return value


def _to_float(value: Any) -> float | None:
    try:
        out = float(value)
    except Exception:
        return None
    if not math.isfinite(out):
        return None
    return out


def _get_nested_value(payload: Mapping[str, Any] | None, path: str) -> Any:
    if not isinstance(payload, Mapping):
        return None
    node: Any = payload
    for token in [part.strip() for part in str(path or "").split(".") if part.strip()]:
        if not isinstance(node, Mapping) or token not in node:
            return None
        node = node[token]
    return node


def _json_write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


@dataclass(frozen=True, slots=True)
class StrategyValidationCase:
    name: str
    description: str
    start_time: str
    end_time: str
    gate_required: bool
    overrides: dict[str, Any]


@dataclass(frozen=True, slots=True)
class StrategyValidationGate:
    name: str
    kind: str
    case: str
    path: str
    value: float
    op: str = ">="
    base_case: str = ""
    level: str = "hard"
    description: str = ""


@dataclass(frozen=True, slots=True)
class StrategyValidationProtocol:
    version: str
    description: str
    promotion_target: str
    defaults: dict[str, Any]
    cases: tuple[StrategyValidationCase, ...]
    gates: tuple[StrategyValidationGate, ...]


class StrategyValidationService:
    """Run structured validation cases for a strategy module."""

    def __init__(
        self,
        session: Callable[..., BacktestSessionOutcome] | None = None,
    ) -> None:
        self.session = session or run_backtest_session

    @staticmethod
    def load_protocol(path: str | Path) -> StrategyValidationProtocol:
        protocol_path = Path(path)
        payload = json.loads(protocol_path.read_text(encoding="utf-8"))
        if not isinstance(payload, Mapping):
            raise TypeError("validation protocol root must be a JSON object")

        cases_raw = payload.get("cases") or []
        if not isinstance(cases_raw, list) or not cases_raw:
            raise ValueError("validation protocol requires non-empty cases")
        gates_raw = payload.get("gates") or []
        if not isinstance(gates_raw, list):
            raise TypeError("validation protocol gates must be a list")

        cases: list[StrategyValidationCase] = []
        seen_case_names: set[str] = set()
        for item in cases_raw:
            if not isinstance(item, Mapping):
                raise TypeError("validation case must be an object")
            name = str(item.get("name") or "").strip()
            if not name:
                raise ValueError("validation case.name is required")
            if name in seen_case_names:
                raise ValueError(f"duplicate validation case: {name}")
            seen_case_names.add(name)
            cases.append(
                StrategyValidationCase(
                    name=name,
                    description=str(item.get("description") or "").strip(),
                    start_time=str(item.get("start_time") or "").strip(),
                    end_time=str(item.get("end_time") or "").strip(),
                    gate_required=bool(item.get("gate_required", True)),
                    overrides=_ensure_dict(item.get("overrides"), label=f"case[{name}].overrides"),
                )
            )

        gates: list[StrategyValidationGate] = []
        for item in gates_raw:
            if not isinstance(item, Mapping):
                raise TypeError("validation gate must be an object")
            name = str(item.get("name") or "").strip()
            case_name = str(item.get("case") or "").strip()
            kind = str(item.get("kind") or "").strip().lower()
            path_str = str(item.get("path") or "").strip()
            level = str(item.get("level") or "hard").strip().lower() or "hard"
            if not name:
                raise ValueError("validation gate.name is required")
            if case_name not in seen_case_names:
                raise ValueError(f"validation gate case not found: {case_name}")
            if kind not in {"threshold", "max_relative_drop"}:
                raise ValueError(f"unsupported validation gate kind: {kind}")
            if level not in {"hard", "warn"}:
                raise ValueError(f"unsupported validation gate level: {level}")
            if not path_str:
                raise ValueError(f"validation gate path is required: {name}")
            raw_value = _to_float(item.get("value"))
            if raw_value is None:
                raise ValueError(f"validation gate value must be numeric: {name}")
            base_case = str(item.get("base_case") or "").strip()
            if kind == "max_relative_drop" and base_case not in seen_case_names:
                raise ValueError(f"validation gate base_case not found: {name}")
            gates.append(
                StrategyValidationGate(
                    name=name,
                    kind=kind,
                    case=case_name,
                    path=path_str,
                    value=raw_value,
                    op=str(item.get("op") or ">=").strip(),
                    base_case=base_case,
                    level=level,
                    description=str(item.get("description") or "").strip(),
                )
            )

        return StrategyValidationProtocol(
            version=str(payload.get("version") or "v1").strip() or "v1",
            description=str(payload.get("description") or "").strip(),
            promotion_target=str(payload.get("promotion_target") or "strategies.validated").strip()
            or "strategies.validated",
            defaults=_ensure_dict(payload.get("defaults"), label="protocol.defaults"),
            cases=tuple(cases),
            gates=tuple(gates),
        )

    @staticmethod
    def _protocol_to_dict(protocol: StrategyValidationProtocol) -> dict[str, Any]:
        return {
            "version": protocol.version,
            "description": protocol.description,
            "promotion_target": protocol.promotion_target,
            "defaults": dict(protocol.defaults),
            "cases": [_serialize_dataclass(item) for item in protocol.cases],
            "gates": [_serialize_dataclass(item) for item in protocol.gates],
        }

    @staticmethod
    def _default_output_root(cfg: AppConfig, *, run_id: str, module: str) -> Path:
        module_slug = _slugify(str(module).split(".")[-1])
        return Path(cfg.paths.repo_root) / "output" / "tools" / "strategy_validation" / f"{run_id}_{module_slug}"

    @staticmethod
    def _case_path_overrides(case_root: Path) -> dict[str, Any]:
        return {
            "paths.data_root": case_root,
            "paths.signal_data": case_root / "signal_data",
            "paths.stock_data": case_root / "stock_data",
            "paths.trade_data": case_root / "trade_data",
            "paths.return_date": case_root / "return_date",
            "paths.return_date_with_returns": case_root / "return_date_with_returns",
            "paths.net_value_unique_date": case_root / "net_value_unique_date",
        }

    @staticmethod
    def _result_payload(result: Any) -> dict[str, Any]:
        if result is None:
            return {}
        final_net_value = getattr(result, "final_net_value", None)
        max_drawdown = getattr(result, "max_drawdown", None)
        return {
            "final_net_value": float(final_net_value) if final_net_value is not None else None,
            "cum_return": (float(final_net_value) - 1.0) if final_net_value is not None else None,
            "max_drawdown": float(max_drawdown) if max_drawdown is not None else None,
            "signal_stock_count": int(getattr(result, "signal_stock_count", 0) or 0),
            "actual_segment_trade_count": int(getattr(result, "actual_segment_trade_count", 0) or 0),
            "actual_segment_avg_trade_return": float(getattr(result, "actual_segment_avg_trade_return", 0.0) or 0.0),
            "actual_segment_win_rate": float(getattr(result, "actual_segment_win_rate", 0.0) or 0.0),
            "duration_sec": float(getattr(result, "duration_sec", 0.0) or 0.0),
        }

    @staticmethod
    def _serialize_mapping(mapping: Mapping[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, value in mapping.items():
            out[str(key)] = str(value) if isinstance(value, Path) else value
        return out

    def _run_case(
        self,
        *,
        base_cfg: AppConfig,
        module: str,
        protocol: StrategyValidationProtocol,
        case: StrategyValidationCase,
        root_dir: Path,
    ) -> dict[str, Any]:
        case_root = root_dir / "cases" / case.name
        defaults_overrides = _ensure_dict(protocol.defaults.get("overrides"), label="protocol.defaults.overrides")
        merged_overrides = dict(defaults_overrides)
        merged_overrides.update(case.overrides)
        merged_overrides.update(self._case_path_overrides(case_root))
        merged_overrides["strategy.module"] = module
        if case.start_time:
            merged_overrides["backtest.start_time"] = case.start_time
        if case.end_time:
            merged_overrides["backtest.end_time"] = case.end_time
        cfg = apply_config_overrides(base_cfg, merged_overrides)

        outcome = self.session(
            cfg,
            raw_print=lambda *args, **kwargs: None,
            print_summary=False,
        )
        run_meta_path = outcome.ctx.run_meta_dir / f"{outcome.ctx.run_id}.json"
        diagnostic_path = outcome.ctx.diagnostic_path
        meta: dict[str, Any] = {}
        if run_meta_path.exists():
            loaded = json.loads(run_meta_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                meta = loaded
        elif isinstance(outcome.ctx.meta, dict):
            meta = dict(outcome.ctx.meta)

        diagnostics_report = outcome.ctx.diagnostic_report if isinstance(outcome.ctx.diagnostic_report, dict) else {}
        diagnostics_snapshot = BacktestDiagnosticsService.build_diagnostic_snapshot(diagnostics_report)
        error_reason = ""
        if outcome.result is None:
            error_reason = str(_get_nested_value(meta, "extra.reason") or "backtest_session_failed")

        return {
            "name": case.name,
            "description": case.description,
            "gate_required": bool(case.gate_required),
            "status": "completed" if outcome.result is not None else "failed",
            "error": error_reason,
            "window": {
                "start_time": cfg.backtest.start_time,
                "end_time": cfg.backtest.end_time,
            },
            "overrides": self._serialize_mapping(merged_overrides),
            "result": self._result_payload(outcome.result),
            "diagnostics": diagnostics_report,
            "diagnostics_snapshot": diagnostics_snapshot,
            "artifacts": {
                "case_root": str(case_root),
                "run_id": outcome.ctx.run_id,
                "log_path": str(outcome.ctx.tag_log_path),
                "run_meta_path": str(run_meta_path) if run_meta_path.exists() else "",
                "diagnostics_path": str(diagnostic_path) if diagnostic_path is not None else "",
            },
            "meta": meta,
        }

    @staticmethod
    def _threshold_passes(*, actual: Any, op: str, expected: float) -> tuple[bool, str]:
        actual_num = _to_float(actual)
        if actual_num is None:
            return False, "value_unavailable"
        if op == ">=":
            return actual_num >= expected, ""
        if op == ">":
            return actual_num > expected, ""
        if op == "<=":
            return actual_num <= expected, ""
        if op == "<":
            return actual_num < expected, ""
        if op == "==":
            return actual_num == expected, ""
        if op == "!=":
            return actual_num != expected, ""
        return False, f"unsupported_op:{op}"

    @staticmethod
    def _relative_drop(base_value: Any, actual_value: Any) -> tuple[float | None, str]:
        base_num = _to_float(base_value)
        actual_num = _to_float(actual_value)
        if base_num is None or actual_num is None:
            return None, "value_unavailable"
        if base_num == 0:
            if actual_num == 0:
                return 0.0, ""
            return None, "base_value_zero"
        drop = max(0.0, (base_num - actual_num) / abs(base_num))
        return float(drop), ""

    def _evaluate_gates(
        self,
        case_results: Mapping[str, dict[str, Any]],
        gates: tuple[StrategyValidationGate, ...],
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for gate in gates:
            case_payload = case_results.get(gate.case) or {}
            actual_value = _get_nested_value(case_payload, gate.path)
            record: dict[str, Any] = {
                "name": gate.name,
                "kind": gate.kind,
                "level": gate.level,
                "description": gate.description,
                "case": gate.case,
                "path": gate.path,
                "display_path": f"{gate.case}.{gate.path}",
                "status": "FAIL",
                "passed": False,
                "actual": actual_value,
                "expected": gate.value,
                "op": gate.op,
                "base_case": gate.base_case,
                "base_value": None,
                "relative_drop": None,
                "error": "",
            }
            if gate.kind == "threshold":
                passed, error = self._threshold_passes(actual=actual_value, op=gate.op, expected=gate.value)
                record["passed"] = passed
                record["status"] = "PASS" if passed else "FAIL"
                record["error"] = error
                results.append(record)
                continue

            base_payload = case_results.get(gate.base_case) or {}
            base_value = _get_nested_value(base_payload, gate.path)
            relative_drop, error = self._relative_drop(base_value, actual_value)
            record["base_value"] = base_value
            record["relative_drop"] = relative_drop
            record["error"] = error
            passed = relative_drop is not None and relative_drop <= gate.value
            record["passed"] = passed
            record["status"] = "PASS" if passed else "FAIL"
            results.append(record)
        return results

    @staticmethod
    def _build_verdict(
        case_results: Mapping[str, dict[str, Any]],
        gate_results: list[dict[str, Any]],
        protocol: StrategyValidationProtocol,
    ) -> dict[str, Any]:
        failed_required_cases = [
            {
                "case": name,
                "status": str(case_result.get("status") or ""),
                "error": str(case_result.get("error") or ""),
            }
            for name, case_result in case_results.items()
            if bool(case_result.get("gate_required", True)) and str(case_result.get("status") or "") != "completed"
        ]
        failed_hard_gates = [
            item
            for item in gate_results
            if str(item.get("level") or "hard") == "hard" and not bool(item.get("passed"))
        ]
        failed_warn_gates = [
            item
            for item in gate_results
            if str(item.get("level") or "hard") == "warn" and not bool(item.get("passed"))
        ]
        passed = not failed_required_cases and not failed_hard_gates
        return {
            "passed": passed,
            "decision": "PASS" if passed else "REJECT",
            "promotion_target": protocol.promotion_target,
            "required_case_failures": failed_required_cases,
            "hard_gate_failures": failed_hard_gates,
            "warn_gate_failures": failed_warn_gates,
            "required_case_count": sum(1 for item in case_results.values() if bool(item.get("gate_required", True))),
            "hard_gate_count": sum(1 for item in gate_results if str(item.get("level") or "hard") == "hard"),
            "warn_gate_count": sum(1 for item in gate_results if str(item.get("level") or "hard") == "warn"),
        }

    @staticmethod
    def _fmt_metric(value: Any) -> str:
        if value is None or value == "":
            return "-"
        if isinstance(value, bool):
            return "true" if value else "false"
        num = _to_float(value)
        if num is None:
            return str(value)
        return f"{num:.4f}"

    def _render_markdown(self, report: dict[str, Any]) -> str:
        lines: list[str] = []
        summary = report.get("summary") or {}
        lines.append("# Strategy Validation Report")
        lines.append("")
        lines.append(f"- Module: `{report.get('module')}`")
        lines.append(f"- Protocol: `{report.get('protocol_version')}`")
        lines.append(f"- Generated At: `{report.get('generated_at')}`")
        lines.append(f"- Decision: `{summary.get('decision')}`")
        lines.append(f"- Promotion Target: `{summary.get('promotion_target')}`")
        lines.append("")

        lines.append("## Cases")
        lines.append("")
        lines.append("| Case | Status | Required | Cum Return | Max Drawdown | Trades | Win Rate | Issues |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
        for item in report.get("cases") or []:
            result = item.get("result") or {}
            diag = item.get("diagnostics_snapshot") or {}
            issue_types = ",".join(str(x) for x in diag.get("issue_types") or []) or "-"
            lines.append(
                "| {name} | {status} | {required} | {cum_return} | {max_drawdown} | {trade_cnt} | {win_rate} | {issues} |".format(
                    name=item.get("name"),
                    status=item.get("status"),
                    required="yes" if item.get("gate_required") else "no",
                    cum_return=self._fmt_metric(result.get("cum_return")),
                    max_drawdown=self._fmt_metric(result.get("max_drawdown")),
                    trade_cnt=self._fmt_metric(result.get("actual_segment_trade_count")),
                    win_rate=self._fmt_metric(result.get("actual_segment_win_rate")),
                    issues=issue_types,
                )
            )
        lines.append("")

        lines.append("## Gates")
        lines.append("")
        lines.append("| Gate | Level | Status | Rule | Actual | Base | Relative Drop |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for item in report.get("gates") or []:
            if item.get("kind") == "threshold":
                rule = f"{item.get('display_path')} {item.get('op')} {self._fmt_metric(item.get('expected'))}"
            else:
                rule = (
                    f"{item.get('display_path')} relative_drop <= {self._fmt_metric(item.get('expected'))} "
                    f"vs {item.get('base_case')}"
                )
            lines.append(
                "| {name} | {level} | {status} | {rule} | {actual} | {base} | {relative_drop} |".format(
                    name=item.get("name"),
                    level=item.get("level"),
                    status=item.get("status"),
                    rule=rule,
                    actual=self._fmt_metric(item.get("actual")),
                    base=self._fmt_metric(item.get("base_value")),
                    relative_drop=self._fmt_metric(item.get("relative_drop")),
                )
            )
        lines.append("")

        hard_failures = summary.get("hard_gate_failures") or []
        case_failures = summary.get("required_case_failures") or []
        warn_failures = summary.get("warn_gate_failures") or []
        lines.append("## Verdict")
        lines.append("")
        if summary.get("passed"):
            lines.append("All required cases completed and all hard gates passed.")
        else:
            if case_failures:
                lines.append("Required case failures:")
                for item in case_failures:
                    lines.append(f"- `{item.get('case')}`: {item.get('error') or item.get('status')}")
            if hard_failures:
                lines.append("Hard gate failures:")
                for item in hard_failures:
                    lines.append(
                        f"- `{item.get('name')}`: actual={self._fmt_metric(item.get('actual'))}, "
                        f"expected={self._fmt_metric(item.get('expected'))}"
                    )
            if warn_failures:
                lines.append("Warn gate failures:")
                for item in warn_failures:
                    lines.append(
                        f"- `{item.get('name')}`: actual={self._fmt_metric(item.get('actual'))}, "
                        f"expected={self._fmt_metric(item.get('expected'))}"
                    )
        return "\n".join(lines).strip() + "\n"

    def run(
        self,
        *,
        base_cfg: AppConfig,
        module: str,
        protocol: StrategyValidationProtocol,
        output_root: str | Path | None = None,
    ) -> dict[str, Any]:
        run_id = create_run_id()
        root_dir = Path(output_root) if output_root is not None else self._default_output_root(base_cfg, run_id=run_id, module=module)
        root_dir.mkdir(parents=True, exist_ok=True)

        case_results = {
            case.name: self._run_case(
                base_cfg=base_cfg,
                module=module,
                protocol=protocol,
                case=case,
                root_dir=root_dir,
            )
            for case in protocol.cases
        }
        gate_results = self._evaluate_gates(case_results, protocol.gates)
        verdict = self._build_verdict(case_results, gate_results, protocol)

        report = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "validation_run_id": run_id,
            "module": module,
            "protocol_version": protocol.version,
            "protocol_description": protocol.description,
            "promotion_target": protocol.promotion_target,
            "output_root": str(root_dir),
            "summary": verdict,
            "cases": [case_results[case.name] for case in protocol.cases],
            "gates": gate_results,
        }
        protocol_resolved = {
            **self._protocol_to_dict(protocol),
            "module": module,
            "generated_at": report["generated_at"],
            "output_root": str(root_dir),
        }

        _json_write(root_dir / "protocol_resolved.json", protocol_resolved)
        _json_write(root_dir / "validation_report.json", report)
        (root_dir / "validation_report.md").write_text(self._render_markdown(report), encoding="utf-8")
        return report


__all__ = [
    "StrategyValidationCase",
    "StrategyValidationGate",
    "StrategyValidationProtocol",
    "StrategyValidationService",
]
