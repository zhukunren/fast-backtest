from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Callable

from config import AppConfig
from core.run_metadata import create_run_id

from .backtest_session_service import BacktestSessionOutcome, run_backtest_session
from .strategy_validation.gates import build_verdict, evaluate_gates
from .strategy_validation.models import StrategyValidationProtocol
from .strategy_validation.protocol import load_protocol
from .strategy_validation.reporting import write_validation_report
from .strategy_validation.runner import default_output_root, run_validation_case


class StrategyValidationService:
    """Run structured validation cases for a strategy module."""

    def __init__(
        self,
        session: Callable[..., BacktestSessionOutcome] | None = None,
    ) -> None:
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
    ) -> dict[str, object]:
        run_id = create_run_id()
        root_dir = Path(output_root) if output_root is not None else default_output_root(
            base_cfg,
            run_id=run_id,
            module=module,
        )
        root_dir.mkdir(parents=True, exist_ok=True)

        case_results = {
            case.name: run_validation_case(
                session=self.session,
                base_cfg=base_cfg,
                module=module,
                protocol=protocol,
                case=case,
                root_dir=root_dir,
            )
            for case in protocol.cases
        }
        gate_results = evaluate_gates(case_results, protocol.gates)
        verdict = build_verdict(case_results, gate_results, protocol)

        report: dict[str, object] = {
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
        write_validation_report(
            root_dir=root_dir,
            protocol=protocol,
            module=module,
            report=report,
        )
        return report


__all__ = ["StrategyValidationService"]
