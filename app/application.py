from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

import pandas as pd

from backtest.portfolio_runner import run_portfolio_backtest_result
from backtest.run_result import PortfolioRunResult, build_portfolio_run_result
from config import AppConfig, get_config
from core.config_validator import validate_config
from core.execution_policy import get_execution_policy
from core.global_store import create_store
from core.output_utils import clear_output_files
from core.reset_registry import reset_all
from core.run_logger import get_run_logger, log_kv
from core.run_metadata import build_run_metadata, create_run_id, write_run_metadata
from core.strategy_spec import get_strategy_risk_config, get_strategy_spec
from strategies import load_strategy

from .console import WarningCollector
from .diagnostics_service import BacktestDiagnosticsService
from .runtime import RuntimeContext


class BacktestApplication:
    """
    Thin application layer for startup lifecycle:
    config -> validation -> strategy load -> backtest -> summary/metadata.
    """

    def __init__(self) -> None:
        self.diagnostics = BacktestDiagnosticsService()

    def run(self) -> None:
        cfg = get_config()
        prev_run_quiet = os.environ.get("RUN_QUIET")
        os.environ["RUN_QUIET"] = "1" if bool(cfg.run.quiet) else "0"
        warn_collector = WarningCollector()
        ctx = self._build_runtime(cfg, raw_print=print, warn_collector=warn_collector)

        try:
            self._reset_global_state()
            execution_policy = self._log_execution_policy(ctx)
            ctx.execution_policy = execution_policy
            if not self._validate_and_log_config(ctx):
                return

            self._log_run_start(ctx)
            self._clear_outputs_if_needed(ctx)

            strategy = self._load_strategy_or_fail(ctx)
            if strategy is None:
                return

            spec, risk_cfg = self._log_strategy_contract(ctx, strategy)
            ctx.strategy_spec = spec
            ctx.risk_cfg = risk_cfg
            ctx.meta = self._write_running_metadata(ctx, strategy_meta=spec)

            result = self._run_backtest(
                ctx,
                strategy,
                spec=spec,
                execution_policy=execution_policy,
                risk_cfg=risk_cfg,
            )
            self.diagnostics.collect_and_write(
                ctx,
                result,
                strategy,
                spec=spec,
                execution_policy=execution_policy,
                risk_cfg=risk_cfg,
                ensure_meta=lambda: self._write_running_metadata(ctx, strategy_meta=ctx.strategy_spec),
            )
            self._print_final_summary(ctx, result)
            self._write_completed_metadata(ctx)
        finally:
            if prev_run_quiet is None:
                os.environ.pop("RUN_QUIET", None)
            else:
                os.environ["RUN_QUIET"] = prev_run_quiet
            os.environ.pop("TAG_LOG_PATH", None)

    @staticmethod
    def _print_info(ctx: RuntimeContext, msg: str) -> None:
        if bool(ctx.cfg.run.quiet):
            return
        print(msg)

    def _build_runtime(
        self,
        cfg: AppConfig,
        *,
        raw_print,
        warn_collector: WarningCollector,
    ) -> RuntimeContext:
        run_id = create_run_id()
        store = create_store()
        output_root = Path(cfg.paths.signal_data).parent
        run_meta_dir = output_root / "run_meta"
        logger = get_run_logger(run_id, output_root / "logs")

        log_path = output_root / "logs" / f"backtest_{run_id}.log"
        os.environ["TAG_LOG_PATH"] = str(log_path)
        warn_collector.set_logger(logger)

        return RuntimeContext(
            cfg=cfg,
            start_ts=time.time(),
            run_id=run_id,
            store=store,
            output_root=output_root,
            run_meta_dir=run_meta_dir,
            logger=logger,
            raw_print=raw_print,
            warn_collector=warn_collector,
            execution_policy=None,
            strategy_spec=None,
            risk_cfg=None,
            meta=None,
        )

    def _reset_global_state(self) -> None:
        """Reset global caches to avoid cross-run contamination."""
        reset_all()

    def _log_execution_policy(self, ctx: RuntimeContext):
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
        except Exception as e:
            ctx.logger.warning("execution_policy_invalid error=%s", e)
            return None

    def _validate_and_log_config(self, ctx: RuntimeContext) -> bool:
        errors, warnings = validate_config(ctx.cfg)
        for msg in warnings:
            print(f"[WARN] {msg}")
            ctx.logger.warning("config_warning: %s", msg)
        if not errors:
            return True

        for msg in errors:
            print(f"[ERROR] {msg}")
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
        ctx.warn_collector.emit_summary(ctx.raw_print)
        return False

    def _log_run_start(self, ctx: RuntimeContext) -> None:
        self._print_info(
            ctx,
            "[RUN] fast_pipeline=%s compute_metrics=%s topn_trade_segments_report=%s"
            % (
                bool(ctx.cfg.run.fast_pipeline),
                bool(ctx.cfg.run.compute_metrics),
                bool(ctx.cfg.run.build_topn_trade_segments_report),
            )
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

    def _clear_outputs_if_needed(self, ctx: RuntimeContext) -> None:
        if ctx.cfg.run.clear_all_tables:
            self._print_info(ctx, "开始清理输出目录（已限定为 config.paths.* 输出路径，避免误删源码）...")
            clear_output_files(ctx.cfg, store=ctx.store)
            self._print_info(ctx, "清理完成")
            return
        if ctx.cfg.run.clear_outputs:
            self._print_info(ctx, "开始清理输出目录...")
            clear_output_files(ctx.cfg, store=ctx.store)

    def _load_strategy_or_fail(self, ctx: RuntimeContext):
        try:
            strategy = load_strategy(ctx.cfg.strategy.module)
            self._print_info(ctx, f"[STRATEGY] 已加载策略: {strategy}")
            return strategy
        except Exception as e:
            ctx.logger.exception("strategy_load_failed module=%s", ctx.cfg.strategy.module)
            print(f"[ERROR] 无法加载策略: {e}")
            print("请检查 config.ini 的 [strategy] module 配置或 STRATEGY_MODULE 环境变量")

            meta = build_run_metadata(
                ctx.cfg,
                run_id=ctx.run_id,
                start_time=ctx.cfg.backtest.start_time,
                end_time=ctx.cfg.backtest.end_time,
                fast_pipeline=ctx.cfg.run.fast_pipeline,
                strategy_module=ctx.cfg.strategy.module,
                strategy_meta=None,
                execution_policy=ctx.execution_policy,
                extra={"status": "failed", "reason": f"load_strategy: {e}"},
            )
            write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
            ctx.warn_collector.emit_summary(ctx.raw_print)
            return None

    def _log_strategy_contract(self, ctx: RuntimeContext, strategy):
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
                    print(f"[WARN] {msg}")
                    ctx.logger.warning("risk_control_config %s", msg)
        except Exception as e:
            ctx.logger.exception("risk_control_config_invalid error=%s", e)
            raise

        self._print_info(
            ctx,
            f"[STRATEGY] TopN={int(spec.top_n)} "
            f"sort_spec={list(spec.sort_spec)} "
            f"portfolio={int(spec.portfolio_num_j)}x{int(spec.portfolio_num_i)}"
        )
        ctx.logger.info("strategy_loaded run_id=%s module=%s", ctx.run_id, ctx.cfg.strategy.module)
        return spec, risk_cfg

    def _write_running_metadata(self, ctx: RuntimeContext, *, strategy_meta) -> dict[str, Any]:
        meta = build_run_metadata(
            ctx.cfg,
            run_id=ctx.run_id,
            start_time=ctx.cfg.backtest.start_time,
            end_time=ctx.cfg.backtest.end_time,
            fast_pipeline=ctx.cfg.run.fast_pipeline,
            strategy_module=ctx.cfg.strategy.module,
            strategy_meta=strategy_meta,
            execution_policy=ctx.execution_policy,
            risk_cfg=ctx.risk_cfg,
            extra={"status": "running"},
        )
        write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
        return meta

    def _run_backtest(self, ctx: RuntimeContext, strategy, *, spec, execution_policy, risk_cfg):
        try:
            return run_portfolio_backtest_result(
                ctx.cfg.backtest.start_time,
                ctx.cfg.backtest.end_time,
                trade_func=strategy.trade_function,
                logger=ctx.logger,
                run_id=ctx.run_id,
                store=ctx.store,
                cfg=ctx.cfg,
                spec=spec,
                execution_policy=execution_policy,
                risk_cfg=risk_cfg,
                strategy=strategy,
            )
        except Exception as e:
            ctx.logger.exception("run_portfolio_backtest_failed run_id=%s", ctx.run_id)
            meta = ctx.meta or self._write_running_metadata(ctx, strategy_meta=None)
            meta["extra"]["status"] = "failed"
            meta["extra"]["reason"] = f"run_portfolio_backtest: {e}"
            meta["duration_sec"] = float(time.time() - ctx.start_ts)
            write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
            ctx.warn_collector.emit_summary(ctx.raw_print)
            raise

    def _print_final_summary(self, ctx: RuntimeContext, result_or_data: PortfolioRunResult | pd.DataFrame | None) -> None:
        run_mode = getattr(ctx.cfg.run, "run_mode", "curve")
        if isinstance(result_or_data, PortfolioRunResult):
            result = result_or_data
        else:
            result = build_portfolio_run_result(
                mode=run_mode,
                data=result_or_data,
                store=getattr(ctx, "store", None),
            )

        ctx.warn_collector.emit_summary(ctx.raw_print)
        ctx.raw_print("\n" + "=" * 50)
        ctx.raw_print("全部任务完成")
        ctx.raw_print(f"回测周期: {ctx.cfg.backtest.start_time} ~ {ctx.cfg.backtest.end_time}")
        ctx.raw_print("回测范围: 创业板、科创板")
        ctx.raw_print(f"总耗时: {time.time() - ctx.start_ts:.2f} 秒")

        if run_mode == "assess":
            self._print_assess_summary(ctx, result.data)
            return

        merged_df = result.data
        if merged_df is None or merged_df.empty or result.final_net_value is None or result.max_drawdown is None:
            return

        if result.signal_stock_count > 0:
            ctx.raw_print(f"出现买入信号的股票数量: {result.signal_stock_count}")
        ctx.raw_print(f"累计收益率: {(result.final_net_value - 1) * 100:.2f}%")
        ctx.raw_print(f"最大回撤: {result.max_drawdown * 100:.2f}%")
        if result.actual_segment_trade_count > 0:
            ctx.raw_print(f"实际交易段交易笔数: {result.actual_segment_trade_count}")
            ctx.raw_print(f"实际交易段平均每笔收益率: {result.actual_segment_avg_trade_return * 100:.2f}%")
            ctx.raw_print(f"实际交易段胜率: {result.actual_segment_win_rate * 100:.2f}%")
        diagnostic_path = getattr(ctx, "diagnostic_path", None)
        diagnostic_report = getattr(ctx, "diagnostic_report", None) or {}
        if diagnostic_path is not None:
            ctx.raw_print(f"诊断文件: {diagnostic_path}")
            issue_count = int(len(diagnostic_report.get("issues") or []))
            ctx.raw_print(f"诊断问题数: {issue_count}")
            for line in list(diagnostic_report.get("feedback_lines") or [])[:3]:
                ctx.raw_print(f"诊断提示: {line}")

        meta = ctx.meta or self._write_running_metadata(ctx, strategy_meta=None)
        meta["result"] = {
            "final_net_value": float(result.final_net_value),
            "cum_return": float(result.final_net_value - 1),
            "max_drawdown": float(result.max_drawdown),
            "signal_stock_count": int(result.signal_stock_count),
            "actual_segment_trade_count": int(result.actual_segment_trade_count),
            "actual_segment_avg_trade_return": float(result.actual_segment_avg_trade_return),
            "actual_segment_win_rate": float(result.actual_segment_win_rate),
        }
        ctx.meta = meta

    def _print_assess_summary(self, ctx: RuntimeContext, summary_df: pd.DataFrame | None) -> None:
        if summary_df is None or summary_df.empty:
            return

        def _sum_col(name: str) -> float:
            if name not in summary_df.columns:
                return 0.0
            return float(pd.to_numeric(summary_df[name], errors="coerce").fillna(0).sum())

        def _avg_by_count(avg_col: str, cnt_col: str) -> float | None:
            if avg_col not in summary_df.columns or cnt_col not in summary_df.columns:
                return None
            avg_ser = pd.to_numeric(summary_df[avg_col], errors="coerce").fillna(0.0)
            cnt_ser = pd.to_numeric(summary_df[cnt_col], errors="coerce").fillna(0.0)
            denom = float(cnt_ser.sum())
            if denom <= 0:
                return 0.0
            return float((avg_ser * cnt_ser).sum() / denom)

        stock_count = int(_sum_col("评估股票数")) if "评估股票数" in summary_df.columns else len(summary_df)
        trade_cnt = _sum_col("交易笔数")
        pos_cnt = _sum_col("收益率为正的交易笔数")
        trade_mul = _sum_col("单笔平均收益率*交易笔数")
        unweighted_avg = _avg_by_count("未加权平均每笔收益率", "未加权交易笔数")
        stock_equal_avg = _avg_by_count("按股票等权平均单笔收益率", "评估股票数")

        avg_rate = trade_mul / trade_cnt if trade_cnt else 0.0
        win_rate = pos_cnt / trade_cnt if trade_cnt else 0.0

        ctx.raw_print(f"评估股票数: {stock_count}")
        ctx.raw_print(f"总交易笔数: {int(trade_cnt)}")
        ctx.raw_print(f"平均单笔收益率: {avg_rate * 100:.2f}%")
        if unweighted_avg is not None:
            ctx.raw_print(f"未加权平均单笔收益率: {unweighted_avg * 100:.2f}%")
        if stock_equal_avg is not None:
            ctx.raw_print(f"按股票等权平均单笔收益率: {stock_equal_avg * 100:.2f}%")
        ctx.raw_print(f"胜率: {win_rate * 100:.2f}%")
        topn_trade_cnt = _sum_col("TopN后交易段交易笔数")
        if topn_trade_cnt > 0:
            topn_avg = _sum_col("TopN后交易段平均每笔收益率")
            topn_win_rate = _sum_col("TopN后交易段胜率")
            ctx.raw_print(f"TopN后交易段交易笔数: {int(topn_trade_cnt)}")
            ctx.raw_print(f"TopN后交易段平均每笔收益率: {topn_avg * 100:.2f}%")
            ctx.raw_print(f"TopN后交易段胜率: {topn_win_rate * 100:.2f}%")

    def _write_completed_metadata(self, ctx: RuntimeContext) -> None:
        meta = ctx.meta or self._write_running_metadata(ctx, strategy_meta=None)
        meta["duration_sec"] = float(time.time() - ctx.start_ts)
        meta["extra"]["status"] = "completed"
        write_run_metadata(ctx.run_meta_dir, meta, filename=f"{ctx.run_id}.json")
        ctx.logger.info("run_complete run_id=%s duration=%.2f", ctx.run_id, meta["duration_sec"])
        self._export_web_data(ctx)

    @staticmethod
    def _export_web_data(ctx: RuntimeContext) -> None:
        """Export run data to web dashboard (best-effort, never fails the run)."""
        try:
            from web.exporter import export_run
            export_run(ctx.store, ctx.run_id)
        except Exception:
            pass


def run_application() -> None:
    BacktestApplication().run()
