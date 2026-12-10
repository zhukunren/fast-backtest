"""Canonical authoring runner with parent-EOF process-tree cleanup."""

from __future__ import annotations

import queue
import re
import sys
import threading
from importlib import import_module

from web.domains.codex.execution.worker_input import BACKTEST_STANDBY_READY, read_commands


def validate_selected_stocks(codes: list[str]) -> None:
    """Keep explicit fixed/single symbols inside the Web stock admission policy."""
    if not codes:
        return
    from config import get_config
    from data import get_all_stocks

    catalog = get_all_stocks(cfg=get_config())
    names = catalog.set_index("stock_code")["stock_name"]
    rejected = [
        code
        for code in sorted(set(codes), key=str.casefold)
        if code.endswith(".BJ")
        or code not in names.index
        or not str(names.get(code, "")).strip()
        or "ST" in str(names.get(code, "")).upper()
    ]
    if rejected:
        raise ValueError(f"指定股票不存在或属于 ST/北交所，不能参与此任务：{rejected}")


def main(*, standby: bool = False) -> int:
    commands: queue.Queue = queue.Queue(maxsize=2)
    owned_container = {"names": []}

    def register(message):
        isolated = message.get("isolated")
        if isinstance(isolated, dict):
            owned_container["names"] = [
                name
                for name in (isolated.get("container_name"), isolated.get("decision_container_name"))
                if isinstance(name, str) and re.fullmatch(r"jshs-strategy-[0-9a-f]{32}", name)
            ]

    def cleanup():
        for name in owned_container["names"]:
            from strategies.isolation.client import remove_owned_container

            remove_owned_container("docker", name)

    threading.Thread(
        target=read_commands, args=(commands,), kwargs={"before_exit": cleanup, "on_message": register}, daemon=True
    ).start()
    if standby:
        for module in ("numpy", "pandas", "pyarrow", "pydantic", "app.agent_backtest_service"):
            import_module(module)
        try:
            import_module("numba")
        except ImportError:
            pass
        print(BACKTEST_STANDBY_READY.decode("ascii"), flush=True)
    command = commands.get()
    if command.get("experiment") is not None:
        return run_experiment(command)
    validate_selected_stocks(command.get("selected_stock_codes", []))
    transfer = command.get("execution_plan")
    if not isinstance(transfer, dict) or type(transfer.get("isolated")) is not bool:
        raise ValueError("backtest command requires an admitted execution plan")
    fixed = command.get("fixed_configuration") is not None
    isolated = command.get("isolated") is not None
    if transfer["isolated"]:
        if fixed == isolated:
            raise ValueError("isolated execution command has inconsistent payloads")
        if fixed:
            return run_fixed_configuration(command["fixed_configuration"], execution_plan=transfer)
        return run_isolated(command)
    if fixed or isolated:
        raise ValueError("trusted execution command contains an isolated payload")
    return run_trusted(command)


def run_trusted(command: dict) -> int:
    import json

    from app.authoring_worker import run_trusted_backtest
    from app.strategy_execution import resolve_strategy_execution
    from backtest.engines.contracts import ResolvedExecution
    from web.strategies.execution_plan import StrategyExecutionPlan

    transfer = command["execution_plan"]
    received = ResolvedExecution.from_dict(transfer["execution"])
    execution = resolve_strategy_execution(received.engine_id, received.run_mode)
    plan = StrategyExecutionPlan.verify_transfer(transfer, execution=execution, isolated=False)
    args = list(command["args"])
    if not args or args[0] != "backtest" or any(item.split("=", 1)[0] == "--execution-profile-json" for item in args):
        raise ValueError("trusted backtest command has an invalid execution-profile transfer")
    return run_trusted_backtest(
        [*args[1:], "--execution-profile-json", json.dumps(plan.execution.to_dict(), sort_keys=True)]
    )


def run_experiment(command):
    import json
    from pathlib import Path

    from strategies.isolation.client import DockerStrategySession, SandboxLimits

    experiment, isolated = command["experiment"], command["isolated"]
    with Path(experiment["code_path"]).open("rb") as handle:
        code = handle.read(200001)
    if len(code) > 200000:
        raise ValueError("experiment source exceeds limit")
    with DockerStrategySession(
        image=isolated["image"],
        container_name=isolated["container_name"],
        limits=SandboxLimits(memory_bytes=isolated["memory_bytes"], timeout_sec=60),
    ) as sandbox:
        result = sandbox.call("experiment", code=code.decode("utf-8"))
    encoded = json.dumps(result, ensure_ascii=True, allow_nan=False).encode("utf-8")
    if len(encoded) > 128 * 1024:
        raise ValueError("experiment result exceeds limit")
    Path(experiment["result_path"]).write_bytes(encoded)
    return 0


def run_isolated(command: dict, *, engine_catalog=None) -> int:
    """Compose the existing authoring runner with a sandbox-owned candidate."""
    from pathlib import Path

    from app.agent_backtest_service import run_agent_strategy_backtest
    from app.strategy_execution import prepare_isolated_strategy
    from strategies.isolation.client import SandboxLimits
    from web.domains.codex.requests.contract import execution_overrides, request_execution
    from web.strategies.execution_plan import StrategyExecutionPlan

    isolated = command["isolated"]
    source_path = Path(isolated["source_path"])
    request = isolated["request"]
    execution = request_execution(request, engine_catalog=engine_catalog)
    plan = StrategyExecutionPlan.verify_transfer(command.get("execution_plan"), execution=execution, isolated=True)
    if not plan.session_roles or ("decision_container_name" in isolated) != ("decision" in plan.session_roles):
        raise ValueError("sandbox sessions differ from the admitted execution roles")
    owner = "strategy_library.generated." + source_path.stem
    names = (isolated["container_name"],)
    if "decision" in plan.session_roles:
        names += (isolated["decision_container_name"],)
    limits = SandboxLimits(memory_bytes=isolated["memory_bytes"], timeout_sec=isolated["timeout_sec"])
    with prepare_isolated_strategy(
        source=source_path.read_bytes(),
        source_path=source_path,
        owner=owner,
        image=isolated["image"],
        container_names=names,
        limits=limits,
    ) as descriptor:
        summary = run_agent_strategy_backtest(
            module_or_path=owner,
            start_time=request["start_date"],
            end_time=request["end_date"],
            output_dir=Path(isolated["output"]),
            extra_overrides=execution_overrides(request, execution=execution),
            min_return=request.get("min_return"),
            max_drawdown=request.get("max_drawdown"),
            min_win_rate=request.get("min_win_rate"),
            prepared_strategy_descriptor=descriptor,
            resolved_execution=execution,
            engine_catalog=engine_catalog,
            panel_debug_stock=request.get("panel_debug_stock", ""),
        )
    return 0 if summary.get("ok") is True else 1


def run_fixed_configuration(configuration: dict, *, execution_plan, engine_catalog=None) -> int:
    import ast
    from pathlib import Path

    from app.agent_backtest_service import run_agent_strategy_backtest
    from strategies.isolation.adapter import fixed_configuration_descriptor
    from web.domains.codex.requests.contract import execution_overrides, fixed_candidate, request_execution
    from web.strategies.execution_plan import StrategyExecutionPlan

    request = configuration["request"]
    execution = request_execution(request, engine_catalog=engine_catalog)
    plan = StrategyExecutionPlan.verify_transfer(execution_plan, execution=execution, isolated=True)
    if plan.session_roles or not execution.uses_config_weights:
        raise ValueError("fixed configuration requires a configuration-owned execution plan")
    source_path = Path(configuration["source_path"])
    source = source_path.read_bytes().decode("utf-8")
    expected = fixed_candidate(request)["source"]
    if source != expected:
        raise ValueError("fixed_configuration_source_changed")
    # Parse only the server-generated literal; no import/exec or candidate class
    # constructor occurs on this declaration-only execution path.
    module = ast.parse(expected)
    metadata = next(ast.literal_eval(node.value) for node in module.body if isinstance(node, ast.Assign))
    owner = "strategy_library.generated." + source_path.stem
    descriptor = fixed_configuration_descriptor(meta=metadata, source=source, source_path=source_path, owner=owner)
    summary = run_agent_strategy_backtest(
        module_or_path=owner,
        start_time=request["start_date"],
        end_time=request["end_date"],
        output_dir=Path(configuration["output"]),
        extra_overrides=execution_overrides(request, execution=execution),
        min_return=request.get("min_return"),
        max_drawdown=request.get("max_drawdown"),
        prepared_strategy_descriptor=descriptor,
        resolved_execution=execution,
        engine_catalog=engine_catalog,
    )
    return 0 if summary.get("ok") is True else 1


if __name__ == "__main__":
    raise SystemExit(main(standby=sys.argv[1:] == ["--standby"]))
