from __future__ import annotations

import time
from pathlib import Path

from config import AppConfig
from core.config_validator import validate_config
from core.execution_policy import get_execution_policy
from core.logging import get_run_logger, log_kv
from core.output_utils import clear_output_files
from core.runtime_cache import create_runtime_cache
from core.run_metadata import build_run_metadata, create_run_id, write_run_metadata
from core.strategy_spec import get_strategy_risk_config, get_strategy_spec
from strategies import load_strategy

from .console import WarningCollector
from .runtime import RuntimeContext


class RuntimeBootstrapService:
    """Build runtime context and handle pre-run validation/load steps."""

    @staticmethod
    def print_info(ctx: RuntimeContext, msg: str) -> None:
        if bool(ctx.cfg.run.quiet):
            return
        print(msg)

    def build_runtime(
        self,
        cfg: AppConfig,
        *,
        raw_print,
        warn_collector: WarningCollector,
    ) -> RuntimeContext:
        run_id = create_run_id()
        runtime_cache = create_runtime_cache()
        output_root = Path(cfg.paths.signal_data).parent
        run_meta_dir = output_root / "run_meta"
        logger = get_run_logger(run_id, output_root / "logs")

        log_path = output_root / "logs" / f"backtest_{run_id}.log"
        warn_collector.set_logger(logger)

        return RuntimeContext(
            cfg=cfg,
            start_ts=time.time(),
            run_id=run_id,
            runtime_cache=runtime_cache,
            output_root=output_root,
            run_meta_dir=run_meta_dir,
            tag_log_path=log_path,
            logger=logger,
            raw_print=raw_print,
            warn_collector=warn_collector,
            execution_policy=None,
            strategy_spec=None,
            risk_cfg=None,
            meta=None,
        )

    def log_execution_policy(self, ctx: RuntimeContext):
        try:
            policy = get_execution_policy(ctx.cfg)
            log_kv(
                ctx.logger,
                "execution_policy",
                buy_timing=policy.buy_timing,
                sell_timing=policy.sell_timing,
                shift_t1_sell=policy.shift_t1_sell,
                allow_intraday=policy.allow_intraday,
            )
            return policy
        except Exception as exc:
            ctx.logger.warning("execution_policy_invalid error=%s", exc)
            return None

    def validate_and_log_config(self, ctx: RuntimeContext) -> bool:
        errors, warnings = validate_config(ctx.cfg)
        for msg in warnings:
            ctx.raw_print(f"[WARN] {msg}")
            ctx.logger.warning("config_warning: %s", msg)
        if not errors:
            return True

        for msg in errors:
            ctx.raw_print(f"[ERROR] {msg}")
            ctx.logger.error("config_error: %s", msg)

        meta = build_run_metadata(
            ctx.cfg,
            run_id=ctx.run_id,
            start_time=ctx.cfg.backtest.start_time,
            end_time=ctx.cfg.backtest.end_time,
            fast_pipeline=ctx.cfg.run.fast_pipeline,
            strategy_module=ctx.cfg.strategy.module,
            strategy_meta=None,
            execution_policy=ctx.execution_policy,
            extra={"status": "failed", "reason": "config_validation"},
        )
        write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
        ctx.meta = meta
        ctx.warn_collector.emit_summary(ctx.raw_print)
        return False

    def log_run_start(self, ctx: RuntimeContext) -> None:
        self.print_info(
            ctx,
            "[RUN] fast_pipeline=%s compute_metrics=%s topn_trade_segments_report=%s"
            % (
                bool(ctx.cfg.run.fast_pipeline),
                bool(ctx.cfg.run.compute_metrics),
                bool(ctx.cfg.run.build_topn_trade_segments_report),
            ),
        )
        prefixes = ",".join(ctx.cfg.backtest.universe_prefixes) or "ALL"
        ctx.logger.info(
            "run_start run_id=%s module=%s universe_prefixes=%s exclude_bj=%s exclude_st=%s",
            ctx.run_id,
            ctx.cfg.strategy.module,
            prefixes,
            ctx.cfg.backtest.exclude_bj,
            ctx.cfg.backtest.exclude_st,
        )

    def clear_outputs_if_needed(self, ctx: RuntimeContext) -> None:
        if ctx.cfg.run.clear_all_tables:
            self.print_info(ctx, "开始清理输出目录（已限定为 config.paths.* 输出路径，避免误删源码）...")
            clear_output_files(ctx.cfg, output_sink=ctx.runtime_cache)
            self.print_info(ctx, "清理完成")
            return
        if ctx.cfg.run.clear_outputs:
            self.print_info(ctx, "开始清理输出目录...")
            clear_output_files(ctx.cfg, output_sink=ctx.runtime_cache)

    def load_strategy_or_fail(self, ctx: RuntimeContext):
        try:
            strategy = load_strategy(ctx.cfg.strategy.module)
            self.print_info(ctx, f"[STRATEGY] 已加载策略: {strategy}")
            return strategy
        except Exception as exc:
            ctx.logger.exception("strategy_load_failed module=%s", ctx.cfg.strategy.module)
            ctx.raw_print(f"[ERROR] 无法加载策略: {exc}")
            ctx.raw_print("请检查 config.ini 的 [strategy] module 配置或 STRATEGY_MODULE 环境变量")

            meta = build_run_metadata(
                ctx.cfg,
                run_id=ctx.run_id,
                start_time=ctx.cfg.backtest.start_time,
                end_time=ctx.cfg.backtest.end_time,
                fast_pipeline=ctx.cfg.run.fast_pipeline,
                strategy_module=ctx.cfg.strategy.module,
                strategy_meta=None,
                execution_policy=ctx.execution_policy,
                extra={"status": "failed", "reason": f"load_strategy: {exc}"},
            )
            write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
            ctx.meta = meta
            ctx.warn_collector.emit_summary(ctx.raw_print)
            return None

    def log_strategy_contract(self, ctx: RuntimeContext, strategy):
        spec = get_strategy_spec(module=strategy)
        risk_cfg = None
        try:
            risk_cfg = get_strategy_risk_config(module=strategy)
            if risk_cfg.enabled:
                warn_dd = float(risk_cfg.warn_dd)
                danger_dd = float(risk_cfg.danger_dd)
                lock_dd = float(risk_cfg.lock_dd)
                if not (lock_dd <= danger_dd <= warn_dd <= 0):
                    msg = (
                        "risk_control thresholds not ordered: "
                        f"lock={lock_dd}, danger={danger_dd}, warn={warn_dd} "
                        "(expected lock<=danger<=warn<=0)"
                    )
                    ctx.raw_print(f"[WARN] {msg}")
                    ctx.logger.warning("risk_control_config %s", msg)
        except Exception:
            ctx.logger.exception("risk_control_config_invalid error")
            raise

        self.print_info(
            ctx,
            f"[STRATEGY] TopN={int(spec.top_n)} "
            f"sort_spec={list(spec.sort_spec)} "
            f"portfolio={int(spec.portfolio_num_j)}x{int(spec.portfolio_num_i)}",
        )
        ctx.logger.info("strategy_loaded run_id=%s module=%s", ctx.run_id, ctx.cfg.strategy.module)
        return spec, risk_cfg
