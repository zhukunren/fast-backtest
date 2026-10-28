"""Canonical authoring runner with parent-EOF process-tree cleanup."""

from __future__ import annotations

import queue
import re
import threading

from web.codex_worker_input import read_commands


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


def main() -> int:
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
    command = commands.get()
    if command.get("experiment") is not None:
        return run_experiment(command)
    validate_selected_stocks(command.get("selected_stock_codes", []))
    if command.get("fixed_configuration") is not None:
        return run_fixed_configuration(command["fixed_configuration"])
    args = command["args"]
    if command.get("isolated") is not None:
        return run_isolated(command)
    from tools.codex_strategy import main as run_canonical

    return run_canonical(args)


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


def run_isolated(command: dict) -> int:
    from contextlib import ExitStack

    """Compose the existing authoring runner with a sandbox-owned candidate."""
    from pathlib import Path

    from strategies.isolation.adapter import isolated_descriptor
    from strategies.isolation.client import DockerStrategySession, SandboxLimits
    from tools.agent_strategy_backtest import run_agent_strategy_backtest
    from web.codex_contract import execution_overrides

    isolated = command["isolated"]
    source_path = Path(isolated["source_path"])
    request = isolated["request"]
    owner = "strategy_library.generated." + source_path.stem
    limits = SandboxLimits(memory_bytes=isolated["memory_bytes"], timeout_sec=isolated["timeout_sec"])
    with ExitStack() as stack:
        session = stack.enter_context(
            DockerStrategySession(image=isolated["image"], limits=limits, container_name=isolated["container_name"])
        )
        decision = None
        if "decision_container_name" in isolated:
            decision = stack.enter_context(
                DockerStrategySession(
                    image=isolated["image"], limits=limits, container_name=isolated["decision_container_name"]
                )
            )
        descriptor = isolated_descriptor(
            source=source_path.read_bytes().decode("utf-8"),
            session=session,
            owner=owner,
            source_path=source_path,
            decision_session=decision,
        )
        summary = run_agent_strategy_backtest(
            module_or_path=owner,
            start_time=request["start_date"],
            end_time=request["end_date"],
            output_dir=Path(isolated["output"]),
            extra_overrides=execution_overrides(request),
            min_return=request.get("min_return"),
            max_drawdown=request.get("max_drawdown"),
            min_win_rate=request.get("min_win_rate"),
            prepared_strategy_descriptor=descriptor,
            panel_debug_stock=request.get("panel_debug_stock", ""),
        )
    return 0 if summary.get("ok") is True else 1


def run_fixed_configuration(configuration: dict) -> int:
    import ast
    from pathlib import Path

    from strategies.isolation.adapter import fixed_configuration_descriptor
    from tools.agent_strategy_backtest import run_agent_strategy_backtest
    from web.codex_contract import execution_overrides, fixed_candidate

    request = configuration["request"]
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
        extra_overrides=execution_overrides(request),
        min_return=request.get("min_return"),
        max_drawdown=request.get("max_drawdown"),
        prepared_strategy_descriptor=descriptor,
    )
    return 0 if summary.get("ok") is True else 1


if __name__ == "__main__":
    raise SystemExit(main())
