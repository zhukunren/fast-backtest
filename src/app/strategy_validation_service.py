from __future__ import annotations

import json
import math
import os
from datetime import datetime
from pathlib import Path
from statistics import NormalDist
from typing import Any, Callable

from backtest.result import CurvePayload, RunResult
from config import AppConfig, apply_config_overrides
from core.panel.identity import DataIdentityError, panel_data_identity
from core.research.campaign import (
    DEFAULT_CAMPAIGN_DB,
    claim_holdout,
    complete_holdout,
    record_attempt,
    register_candidate,
    resolve_campaign_db_path,
)
from core.research_identity import stable_hash, strategy_source_identity
from core.runtime.metadata import create_run_id

from .backtest_session_service import BacktestSessionOutcome, run_backtest_session
from .diagnostics_service import build_diagnostic_snapshot
from .runtime_request import SessionRequest
from .session_metadata import read_session_meta_reason
from .strategy_validation.common import ensure_dict, slugify
from .strategy_validation.gates import build_verdict, evaluate_gates
from .strategy_validation.models import StrategyValidationCase, StrategyValidationProtocol
from .strategy_validation.protocol import load_protocol, protocol_to_dict
from .strategy_validation.reporting import write_validation_report
from .strategy_validation.trust import build_validation_preflight


def default_output_root(cfg: AppConfig, *, run_id: str, module: str) -> Path:
    module_slug = slugify(str(module).split(".")[-1])
    return Path(cfg.paths.repo_root) / "output" / "tools" / "strategy_validation" / f"{run_id}_{module_slug}"


def _case_path_overrides(case_root: Path) -> dict[str, Any]:
    return {
        "paths.signal_data": case_root / "signal_data",
        "paths.stock_data": case_root / "stock_data",
        "paths.trade_data": case_root / "trade_data",
        "paths.return_date": case_root / "return_date",
        "paths.return_date_with_returns": case_root / "return_date_with_returns",
        "paths.net_value_unique_date": case_root / "net_value_unique_date",
    }


def _result_payload(result: Any) -> dict[str, Any]:
    if not isinstance(result, RunResult) or not isinstance(result.payload, CurvePayload):
        return {}
    payload = result.payload
    metrics = payload.metrics
    final_net_value = metrics.final_net_value if metrics is not None else None
    max_drawdown = metrics.max_drawdown if metrics is not None else None
    statistical: dict[str, Any] = {
        "daily_return_count": 0,
        "mean_daily_return": None,
        "daily_return_std": None,
        "annualized_sharpe": None,
        "positive_mean_p_value": None,
    }
    net_value_df = payload.equity_curve
    if hasattr(net_value_df, "columns") and len(net_value_df) > 1:
        value_col = next(
            (name for name in ("sum_net_value", "net_value", "portfolio_value") if name in net_value_df.columns), None
        )
        if value_col is not None:
            returns = (
                net_value_df[value_col]
                .astype(float)
                .pct_change()
                .replace([float("inf"), float("-inf")], float("nan"))
                .dropna()
            )
            count = int(len(returns))
            mean = float(returns.mean()) if count else None
            std = float(returns.std(ddof=1)) if count > 1 else None
            p_value = None
            sharpe = None
            if count >= 20 and std is not None and std > 0.0 and mean is not None:
                z_score = mean / (std / math.sqrt(count))
                p_value = float(1.0 - NormalDist().cdf(z_score))
                sharpe = float(mean / std * math.sqrt(252.0))
            statistical = {
                "daily_return_count": count,
                "mean_daily_return": mean,
                "daily_return_std": std,
                "annualized_sharpe": sharpe,
                "positive_mean_p_value": p_value,
            }
    return {
        "final_net_value": float(final_net_value) if final_net_value is not None else None,
        "cum_return": (float(final_net_value) - 1.0) if final_net_value is not None else None,
        "max_drawdown": float(max_drawdown) if max_drawdown is not None else None,
        "signal_stock_count": int(result.request.signal_stock_count),
        "actual_segment_trade_count": int(metrics.actual_segment_trade_count if metrics is not None else 0),
        "actual_segment_avg_trade_return": float(
            metrics.actual_segment_avg_trade_return if metrics is not None else 0.0
        ),
        "actual_segment_win_rate": float(metrics.actual_segment_win_rate if metrics is not None else 0.0),
        "duration_sec": float(getattr(result, "duration_sec", 0.0) or 0.0),
        **statistical,
    }


def _strategy_contract_check(descriptor: Any, *, strict: bool) -> dict[str, Any]:
    if descriptor is None:
        return {"ok": None, "status": "not_evaluated", "strict": bool(strict), "evaluated": False, "issues": []}
    try:
        from strategies.api import validate_strategy_contract

        report = dict(validate_strategy_contract(descriptor.spec, strict=bool(strict)))
        report["evaluated"] = True
        return report
    except Exception as exc:
        return {
            "ok": False,
            "status": "fail",
            "strict": bool(strict),
            "evaluated": True,
            "issues": [
                {
                    "severity": "error",
                    "code": "strategy_contract_validation_failed",
                    "message": f"{type(exc).__name__}: {exc}",
                }
            ],
        }


def run_validation_case(
    *,
    session: Callable[..., BacktestSessionOutcome],
    base_cfg: AppConfig,
    module: str,
    protocol: StrategyValidationProtocol,
    case: StrategyValidationCase,
    root_dir: Path,
    strict_contract: bool = False,
) -> dict[str, Any]:
    case_root = root_dir / "cases" / case.name
    defaults_overrides = ensure_dict(protocol.defaults.get("overrides"), label="protocol.defaults.overrides")
    merged_overrides = dict(defaults_overrides)
    merged_overrides.update(case.overrides)
    merged_overrides.update(_case_path_overrides(case_root))
    merged_overrides["strategy.module"] = module
    if case.start_time:
        merged_overrides["backtest.start_time"] = case.start_time
    if case.end_time:
        merged_overrides["backtest.end_time"] = case.end_time
    cfg = apply_config_overrides(base_cfg, merged_overrides)

    request = SessionRequest.from_config(cfg, stock_code_list=case.stock_code_list)
    outcome = session(request, raw_print=lambda *args, **kwargs: None, print_summary=False)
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
    diagnostics_snapshot = build_diagnostic_snapshot(diagnostics_report)
    error_reason = ""
    if outcome.result is None:
        error_reason = read_session_meta_reason(meta, default="backtest_session_failed")
    contract_check = _strategy_contract_check(
        getattr(outcome.ctx, "strategy_descriptor", None), strict=bool(strict_contract)
    )

    return {
        "name": case.name,
        "description": case.description,
        "gate_required": bool(case.gate_required),
        "status": "completed" if outcome.result is not None else "failed",
        "error": error_reason,
        "window": {"start_time": cfg.backtest.start_time, "end_time": cfg.backtest.end_time},
        "overrides": {
            str(key): str(value) if isinstance(value, Path) else value for key, value in merged_overrides.items()
        },
        "stock_code_list": list(case.stock_code_list or ()),
        "result": _result_payload(outcome.result),
        "contract_check": contract_check,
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


class StrategyValidationService:
    """Run structured validation cases for a strategy module."""

    def __init__(self, session: Callable[..., BacktestSessionOutcome] | None = None) -> None:
        self.session = session or run_backtest_session

    @staticmethod
    def load_protocol(path: str | Path) -> StrategyValidationProtocol:
        return load_protocol(path)

    def run(
        self,
        *,
        base_cfg: AppConfig,
        module: str,
        protocol: StrategyValidationProtocol,
        output_root: str | Path | None = None,
        campaign_id: str = "",
        candidate_id: str = "",
        campaign_db: str | Path | None = None,
        promotion: bool = False,
    ) -> dict[str, object]:
        run_id = create_run_id()
        root_dir = (
            Path(output_root)
            if output_root is not None
            else default_output_root(base_cfg, run_id=run_id, module=module)
        )
        protocol_payload = protocol_to_dict(protocol)
        protocol_sha256 = stable_hash(protocol_payload)
        repo_root = Path(base_cfg.paths.repo_root)
        governance_spec = dict(protocol.research_governance)
        explicit_campaign_db = str(campaign_db).strip() if campaign_db is not None else ""
        protocol_campaign_db = str(governance_spec.get("campaign_db") or "").strip()
        if explicit_campaign_db:
            selected_campaign_db: str | Path | None = campaign_db
            campaign_db_source = "argument"
        elif protocol_campaign_db:
            selected_campaign_db = protocol_campaign_db
            campaign_db_source = "protocol"
        else:
            selected_campaign_db = DEFAULT_CAMPAIGN_DB
            campaign_db_source = "default"
        db_path = resolve_campaign_db_path(selected_campaign_db, repo_root=repo_root)
        root_dir.mkdir(parents=True, exist_ok=True)

        source_identity = strategy_source_identity(module, repo_root=repo_root)
        role = str(governance_spec.get("role") or "diagnostic").strip().casefold()
        validation_profile = "promotion" if bool(promotion) or role == "sealed_holdout" else "draft"
        preflight = build_validation_preflight(module, repo_root=repo_root, profile=validation_profile)
        effective_campaign_id = str(campaign_id or governance_spec.get("campaign_id") or "").strip()
        effective_candidate_id = str(candidate_id or governance_spec.get("candidate_id") or "").strip()
        governance_issues: list[dict[str, str]] = []
        if role not in {"diagnostic", "sealed_holdout"}:
            governance_issues.append(
                {
                    "severity": "error",
                    "code": "research_governance_role_invalid",
                    "message": f"unsupported research_governance.role: {role}",
                }
            )
        if bool(effective_campaign_id) != bool(effective_candidate_id):
            governance_issues.append(
                {
                    "severity": "error",
                    "code": "research_campaign_identity_incomplete",
                    "message": "campaign_id and candidate_id must be provided together",
                }
            )
        if role == "sealed_holdout" and not (effective_campaign_id and effective_candidate_id):
            governance_issues.append(
                {
                    "severity": "error",
                    "code": "sealed_holdout_identity_required",
                    "message": "sealed holdout requires a frozen campaign_id and candidate_id",
                }
            )
        if governance_issues:
            preflight["issues"] = [*(preflight.get("issues") or []), *governance_issues]
            preflight["ok"] = False
            preflight["status"] = "fail"

        verify_data_content = validation_profile == "promotion" and bool(preflight.get("ok"))
        try:
            data_identity = panel_data_identity(base_cfg, verify_content=verify_data_content)
        except DataIdentityError as exc:
            preflight["issues"] = [
                *(preflight.get("issues") or []),
                {"severity": "error", "code": "panel_data_identity_invalid", "message": str(exc)},
            ]
            preflight["ok"] = False
            preflight["status"] = "fail"
            panel_cfg = getattr(base_cfg, "panel", None)
            data_identity = {
                "source": str(getattr(panel_cfg, "source", "") or "").strip().casefold(),
                "path": str(getattr(panel_cfg, "path", "") or "").strip(),
                "exists": False,
                "content_verified": False,
                "error": str(exc),
            }
        campaign_snapshot: dict[str, object] = {}
        holdout_claimed = False
        if preflight.get("ok") and effective_campaign_id and effective_candidate_id:
            if role == "sealed_holdout":
                campaign_snapshot = claim_holdout(
                    db_path,
                    campaign_id=effective_campaign_id,
                    candidate_id=effective_candidate_id,
                    source_sha256=str(source_identity.get("sha256") or ""),
                    protocol_sha256=protocol_sha256,
                    validation_run_id=run_id,
                )
                holdout_claimed = True
            else:
                campaign_snapshot = register_candidate(
                    db_path,
                    campaign_id=effective_campaign_id,
                    candidate_id=effective_candidate_id,
                    source_sha256=str(source_identity.get("sha256") or ""),
                    module=module,
                )

        case_results = {}
        if preflight.get("ok"):
            case_results = {
                case.name: run_validation_case(
                    session=self.session,
                    base_cfg=base_cfg,
                    module=module,
                    protocol=protocol,
                    case=case,
                    root_dir=root_dir,
                    strict_contract=validation_profile == "promotion",
                )
                for case in protocol.cases
            }
        else:
            case_results = {
                case.name: {
                    "name": case.name,
                    "description": case.description,
                    "gate_required": bool(case.gate_required),
                    "status": "skipped",
                    "error": "validation_preflight_failed",
                    "window": {"start_time": case.start_time, "end_time": case.end_time},
                    "overrides": {},
                    "stock_code_list": list(case.stock_code_list or ()),
                    "result": {},
                    "contract_check": _strategy_contract_check(None, strict=validation_profile == "promotion"),
                    "diagnostics": {},
                    "diagnostics_snapshot": {},
                    "artifacts": {"case_root": str(root_dir / "cases" / case.name)},
                    "meta": {},
                }
                for case in protocol.cases
            }
        git_identity = next(
            (
                dict((payload.get("meta") or {}).get("git") or {})
                for payload in case_results.values()
                if isinstance((payload.get("meta") or {}).get("git"), dict) and (payload.get("meta") or {}).get("git")
            ),
            {},
        )
        if not git_identity:
            try:
                injected_git = json.loads(os.environ.get("CODEX_GIT_IDENTITY_JSON", ""))
            except json.JSONDecodeError:
                injected_git = {}
            if isinstance(injected_git, dict):
                git_identity = dict(injected_git)
        identity = {
            "strategy_source": source_identity,
            "protocol_sha256": protocol_sha256,
            "data": data_identity,
            "case_config_hashes": {
                name: stable_hash((payload.get("meta") or {}).get("config") or {})
                for name, payload in sorted(case_results.items(), key=lambda item: item[0].casefold())
            },
            "git": git_identity,
        }
        gate_results = evaluate_gates(case_results, protocol.gates)
        multiplicity_gate: dict[str, object] | None = None
        if role == "sealed_holdout" and campaign_snapshot:
            p_values = [
                payload.get("result", {}).get("positive_mean_p_value")
                for payload in case_results.values()
                if bool(payload.get("gate_required", True)) and isinstance(payload.get("result"), dict)
            ]
            numeric_p_values = [float(value) for value in p_values if value is not None]
            familywise_alpha = campaign_snapshot.get("familywise_alpha")
            max_candidates = campaign_snapshot.get("max_candidates")
            if (
                not isinstance(familywise_alpha, (int, float))
                or isinstance(familywise_alpha, bool)
                or not isinstance(max_candidates, int)
                or isinstance(max_candidates, bool)
                or max_candidates < 1
            ):
                raise ValueError("campaign multiplicity settings are invalid")
            corrected_alpha = float(familywise_alpha) / max_candidates
            worst_p_value = max(numeric_p_values) if numeric_p_values else None
            multiplicity_gate = {
                "name": "sealed_holdout_bonferroni",
                "kind": "threshold",
                "level": "hard",
                "description": "One-sided positive-mean test adjusted by the pre-registered candidate budget.",
                "case": "sealed_holdout",
                "path": "result.positive_mean_p_value",
                "display_path": "sealed_holdout.result.positive_mean_p_value",
                "status": "PASS" if worst_p_value is not None and worst_p_value <= corrected_alpha else "FAIL",
                "passed": bool(worst_p_value is not None and worst_p_value <= corrected_alpha),
                "actual": worst_p_value,
                "expected": corrected_alpha,
                "op": "<=",
                "base_case": "",
                "base_value": None,
                "relative_drop": None,
                "error": "" if worst_p_value is not None else "insufficient_daily_returns",
            }
            gate_results.append(multiplicity_gate)
        verdict = build_verdict(
            case_results,
            gate_results,
            protocol,
            preflight=preflight,
            require_strict_contract=validation_profile == "promotion",
        )
        research_governance = {
            "role": role,
            "sealed_holdout": role == "sealed_holdout",
            "campaign_id": effective_campaign_id,
            "candidate_id": effective_candidate_id,
            "campaign_db": str(db_path),
            "campaign_db_source": campaign_db_source,
            "campaign_status": campaign_snapshot.get("status") if campaign_snapshot else "",
            "sealed_protocol_sha256": (campaign_snapshot.get("sealed_protocol_sha256") if campaign_snapshot else ""),
            "protocol_sha256": protocol_sha256,
            "max_candidates": campaign_snapshot.get("max_candidates") if campaign_snapshot else None,
            "familywise_alpha": campaign_snapshot.get("familywise_alpha") if campaign_snapshot else None,
            "multiplicity_gate": multiplicity_gate or {},
            "holdout_claimed": holdout_claimed,
            "validation_profile": validation_profile,
        }
        if campaign_snapshot and effective_campaign_id and effective_candidate_id:
            record_attempt(
                db_path,
                campaign_id=effective_campaign_id,
                candidate_id=effective_candidate_id,
                source_sha256=str(source_identity.get("sha256") or ""),
                phase=role,
                status="pass" if verdict.get("passed") else "reject",
                run_ref=run_id,
                payload={"decision": verdict.get("decision"), "protocol_sha256": protocol_sha256},
            )
        if holdout_claimed:
            complete_holdout(
                db_path,
                campaign_id=effective_campaign_id,
                candidate_id=effective_candidate_id,
                decision=str(verdict.get("decision") or ""),
            )

        report: dict[str, object] = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "validation_run_id": run_id,
            "module": module,
            "protocol_version": protocol.version,
            "protocol_description": protocol.description,
            "promotion_target": protocol.promotion_target,
            "output_root": str(root_dir),
            "preflight": preflight,
            "identity": identity,
            "research_governance": research_governance,
            "summary": verdict,
            "cases": [case_results[case.name] for case in protocol.cases],
            "gates": gate_results,
        }
        write_validation_report(root_dir=root_dir, protocol=protocol, module=module, report=report)
        return report


__all__ = ["StrategyValidationService"]
