"""Test fixtures composing the real preparation, compute and report boundaries."""

from __future__ import annotations

from backtest.artifacts.runtime import project_run_result_artifacts
from backtest.context import RunControl, create_prepared_context, prepare_backtest
from backtest.orchestration import run_prepared_backtest


def _bind_fixture_plan(preparation):
    """Compile lightweight test doubles at their explicit loading boundary."""
    from types import SimpleNamespace

    from strategies.protocol import StrategyPlan

    strategy = preparation.get("strategy")
    descriptor = preparation.get("strategy_descriptor")
    if strategy is None or getattr(descriptor, "plan", None) is not None:
        return
    cfg = preparation.get("cfg")
    run_mode = str(getattr(getattr(cfg, "run", None), "run_mode", "curve"))
    meta = getattr(strategy, "STRATEGY_META", {})
    mode = str(meta.get("execution_mode", "single" if run_mode == "single" else "panel"))
    plan = StrategyPlan.compile(
        module_path=type(strategy).__module__,
        strategy=strategy,
        execution_mode=mode,
        feature_graph=getattr(strategy, "FEATURE_GRAPH", None),
    )
    values = dict(vars(descriptor)) if descriptor is not None else {}
    preparation["strategy_descriptor"] = SimpleNamespace(**{**values, "strategy": strategy, "plan": plan})


def compute_test_backtest(
    start_time,
    end_time,
    *,
    cfg,
    execution_cache=None,
    runtime_resources=None,
    logger=None,
    run_id=None,
    board_member_cache=None,
    defer_artifact_publish=False,
    **preparation,
):
    preparation = {"cfg": cfg, "start_time": start_time, "end_time": end_time, **preparation}
    _bind_fixture_plan(preparation)
    prepared = prepare_backtest(**preparation)
    control = RunControl.from_runtime_resources(runtime_resources)
    result = run_prepared_backtest(
        prepared,
        execution_cache=execution_cache,
        runtime_resources=runtime_resources,
        control=control,
        logger=logger,
        run_id=run_id,
        board_member_cache=board_member_cache,
    )
    if prepared.artifact_policy.writes_outputs:
        result = project_run_result_artifacts(
            cfg=cfg,
            result=result,
            strategy_descriptor=prepared.strategy_descriptor,
            control=control,
            defer_publish=defer_artifact_publish,
            logger=logger,
        )
    return result


def build_test_context(
    *,
    timing_cache=None,
    board_member_cache=None,
    board_time_cache=None,
    trade_state_runtime=None,
    trade_calendar_cache=None,
    net_value_runtime=None,
    execution_cache=None,
    runtime_resources=None,
    logger=None,
    run_id=None,
    **preparation,
):
    _bind_fixture_plan(preparation)
    prepared = prepare_backtest(**preparation)
    return create_prepared_context(
        prepared,
        timing_cache=timing_cache,
        board_member_cache=board_member_cache,
        board_time_cache=board_time_cache,
        trade_state_runtime=trade_state_runtime,
        trade_calendar_cache=trade_calendar_cache,
        net_value_runtime=net_value_runtime,
        execution_cache=execution_cache,
        runtime_resources=runtime_resources,
        logger=logger,
        run_id=run_id,
    )
