from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.local_artifact_paths import model_cache_dir

from tools.paper_experiments.common import (  # noqa: E402
    DEFAULT_PROTOCOL_PATH,
    PaperExperimentError,
    load_protocol,
)
from tools.paper_experiments.codex_cli_agent_workflow import (  # noqa: E402
    run_codex_cli_agent_experiment,
)
from tools.paper_experiments.codex_cli_revalidation import (  # noqa: E402
    revalidate_codex_candidates,
)
from tools.paper_experiments.agent_workflow import (  # noqa: E402
    run_agent_workflow_experiment,
)
from tools.paper_experiments.contracts import run_contract_experiment  # noqa: E402
from tools.paper_experiments.performance import (  # noqa: E402
    run_performance_experiment,
    run_performance_worker,
)
from tools.paper_experiments.replay import (  # noqa: E402
    compare_replay_series,
    run_replay_series,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    protocol = subparsers.add_parser("protocol", help="Print the frozen protocol identity.")
    protocol.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL_PATH)

    performance = subparsers.add_parser(
        "performance",
        help="Run the paired reference versus panel-native performance experiment.",
    )
    performance.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL_PATH)
    performance.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Required evidence directory; paper runs never choose an implicit output path.",
    )

    contracts = subparsers.add_parser(
        "contracts",
        help="Run the frozen quantitative-domain contract fault benchmark.",
    )
    contracts.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL_PATH)
    contracts.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Required evidence directory; paper runs never choose an implicit output path.",
    )

    agent_workflow = subparsers.add_parser(
        "agent-workflow",
        help="Run the frozen local-LLM strategy-repair workflow experiment.",
    )
    agent_workflow.add_argument("--protocol", type=Path, required=True)
    agent_workflow.add_argument(
        "--model-dir",
        type=Path,
        default=model_cache_dir(
            "Qwen2.5-Coder-1.5B-Instruct",
            "2e1fd397ee46e1388853d2af2c993145b0f1098a",
        ),
    )

    codex_agent = subparsers.add_parser(
        "codex-agent-workflow",
        help="Run the isolated Codex CLI replication of the agent workflow study.",
    )
    codex_agent.add_argument(
        "--protocol",
        type=Path,
        default=ROOT / "tools" / "paper_experiments" / "protocol_agent_study.json",
    )

    codex_revalidate = subparsers.add_parser(
        "codex-agent-revalidate",
        help="Revalidate Codex candidates against the current source tree.",
    )
    codex_revalidate.add_argument("--report", type=Path, required=True)
    codex_revalidate.add_argument("--output", type=Path, required=True)
    codex_agent.add_argument(
        "--overlay",
        type=Path,
        default=(
            ROOT
            / "tools"
            / "paper_experiments"
            / "protocol_codex_cli_agent_study_overlay.json"
        ),
    )
    codex_agent.add_argument("--provider-base-url", required=True)
    codex_agent.add_argument("--auth-json", type=Path)
    codex_agent.add_argument("--api-key-env", default="CODEX_API_KEY")
    codex_agent.add_argument("--codex-executable", default="codex")
    codex_agent.add_argument("--timeout-sec", type=float, default=300.0)
    codex_agent.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Required evidence directory; paper runs never choose an implicit output path.",
    )
    agent_workflow.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Required evidence directory; paper runs never choose an implicit output path.",
    )

    replay = subparsers.add_parser(
        "replay",
        help="Run deterministic normalized replay repeats.",
    )
    replay.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL_PATH)
    replay.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Required evidence directory; paper runs never choose an implicit output path.",
    )
    replay.add_argument("--environment-label", default="windows_native")
    replay.add_argument("--cases", default="")
    replay.add_argument(
        "--repeats",
        type=int,
        default=0,
        help="Pilot override; zero uses the frozen formal repeat count.",
    )

    replay_compare = subparsers.add_parser(
        "replay-compare",
        help="Compare two replay series reports by exact normalized digest.",
    )
    replay_compare.add_argument("--left", type=Path, required=True)
    replay_compare.add_argument("--right", type=Path, required=True)
    replay_compare.add_argument("--output", type=Path, required=True)
    performance.add_argument("--cases", default="")
    performance.add_argument(
        "--pairs",
        type=int,
        default=0,
        help="Pilot override; zero uses the frozen formal pair count.",
    )

    worker = subparsers.add_parser("performance-worker", help=argparse.SUPPRESS)
    worker.add_argument("--protocol", type=Path, required=True)
    worker.add_argument("--case", required=True)
    worker.add_argument("--mode", choices=("reference", "panel_native"), required=True)
    worker.add_argument("--output-dir", type=Path, required=True)
    worker.add_argument("--result-json", type=Path, required=True)
    worker.add_argument("--marker", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "protocol":
            protocol, path, digest = load_protocol(args.protocol)
            print(
                json.dumps(
                    {
                        "experiment_id": protocol["experiment_id"],
                        "path": str(path),
                        "sha256": digest,
                    },
                    ensure_ascii=True,
                    sort_keys=True,
                )
            )
            return 0
        if args.command == "performance-worker":
            run_performance_worker(
                protocol_path=args.protocol,
                case_id=args.case,
                mode=args.mode,
                output_dir=args.output_dir,
                result_path=args.result_json,
                marker_path=args.marker,
            )
            return 0
        if args.command == "performance":
            cases = tuple(
                item.strip()
                for item in str(args.cases).split(",")
                if item.strip()
            )
            report = run_performance_experiment(
                protocol_path=args.protocol,
                output_dir=args.output_dir,
                case_ids=cases,
                pairs_override=int(args.pairs) or None,
            )
            print(
                json.dumps(
                    {
                        "valid": report["valid"],
                        "mode": report["mode"],
                        "cases": report["cases"],
                        "report": str(Path(args.output_dir).resolve() / "report.json"),
                    },
                    ensure_ascii=True,
                    sort_keys=True,
                )
            )
            return 0 if report["valid"] else 1
        if args.command == "contracts":
            report = run_contract_experiment(
                protocol_path=args.protocol,
                output_dir=args.output_dir,
            )
            print(
                json.dumps(
                    {
                        "valid": report["valid"],
                        "completed_sample_count": report["completed_sample_count"],
                        "report": str(Path(args.output_dir).resolve() / "report.json"),
                    },
                    ensure_ascii=True,
                    sort_keys=True,
                )
            )
            return 0 if report["valid"] else 1
        if args.command == "agent-workflow":
            report = run_agent_workflow_experiment(
                protocol_path=args.protocol,
                model_dir=args.model_dir,
                output_dir=args.output_dir,
            )
            print(
                json.dumps(
                    {
                        "valid": report["valid"],
                        "session_count": report["session_count"],
                        "report": str(Path(args.output_dir).resolve() / "report.json"),
                    },
                    ensure_ascii=True,
                    sort_keys=True,
                )
            )
            return 0 if report["valid"] else 1
        if args.command == "codex-agent-workflow":
            report = run_codex_cli_agent_experiment(
                base_protocol_path=args.protocol,
                overlay_path=args.overlay,
                output_dir=args.output_dir,
                provider_base_url=str(args.provider_base_url),
                auth_json=args.auth_json,
                api_key_env=str(args.api_key_env),
                codex_executable=str(args.codex_executable),
                timeout_sec=float(args.timeout_sec),
            )
            print(
                json.dumps(
                    {
                        "valid": report["valid"],
                        "session_count": report["session_count"],
                        "call_count": report["codex_cli_audit"]["call_count"],
                        "report": str(Path(args.output_dir).resolve() / "report.json"),
                    },
                    ensure_ascii=True,
                    sort_keys=True,
                )
            )
            return 0 if report["valid"] else 1
        if args.command == "codex-agent-revalidate":
            report = revalidate_codex_candidates(
                report_path=args.report,
                output_path=args.output,
            )
            print(
                json.dumps(
                    {
                        "valid": report["valid"],
                        "session_count": report["session_count"],
                        "all_oracles_passed": report["all_oracles_passed"],
                        "all_feedback_passed": report["all_feedback_passed"],
                        "output": str(Path(args.output).resolve()),
                    },
                    ensure_ascii=True,
                    sort_keys=True,
                )
            )
            return 0 if report["valid"] else 1
        if args.command == "replay":
            cases = tuple(
                item.strip()
                for item in str(args.cases).split(",")
                if item.strip()
            )
            report = run_replay_series(
                protocol_path=args.protocol,
                output_dir=args.output_dir,
                environment_label=args.environment_label,
                repeats_override=int(args.repeats) or None,
                case_ids=cases,
            )
            print(
                json.dumps(
                    {
                        "valid": report["valid"],
                        "mode": report["mode"],
                        "repeat_count": report["repeat_count"],
                        "normalized_digest": report["normalized_digest"],
                        "report": str(Path(args.output_dir).resolve() / "series_report.json"),
                    },
                    ensure_ascii=True,
                    sort_keys=True,
                )
            )
            return 0 if report["valid"] else 1
        if args.command == "replay-compare":
            report = compare_replay_series(
                left_report_path=args.left,
                right_report_path=args.right,
                output_path=args.output,
            )
            print(json.dumps(report, ensure_ascii=True, sort_keys=True))
            return 0 if report["equal"] else 1
    except PaperExperimentError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
