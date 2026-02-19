"""两层AI引擎系统：基础引擎(普通用户) + 迭代引擎(VIP用户)"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional
import json
import traceback
from datetime import datetime

from ai.constraint_parser import Constraint, ConstraintParser
from ai.strategy_generator import StrategyGenerator
from ai.backtest_executor import BacktestExecutor
from ai.metrics_analyzer import MetricsAnalyzer
from ai.qwen_client import QwenClient
from ai.logger import get_logger
from ai.path_utils import sanitize_strategy_name
from ai.strategy_security import validate_strategy_code_security
from config import get_config


class BasicAIEngine:
    """基础AI引擎 - 普通用户使用

    功能：
    1. 一键生成策略
    2. 自动回测
    3. 查看结果
    """

    def __init__(self):
        cfg = get_config()
        self.client = QwenClient(
            api_key=cfg.ai.api_key,
            model=cfg.ai.model,
            base_url=cfg.ai.base_url,
            timeout_sec=cfg.ai.timeout_sec,
        )
        self.generator = StrategyGenerator(
            self.client,
            Path("strategies/templates/template.py"),
            temperature=cfg.ai.temperature,
            max_tokens=cfg.ai.max_tokens,
        )
        self.executor = BacktestExecutor()
        self.analyzer = MetricsAnalyzer()
        self.output_dir = Path(cfg.ai.output_dir)
        self.logger = get_logger("ai_basic")

    def generate_and_backtest(
        self,
        request: str,
        strategy_name: str,
        start_time: str,
        end_time: str,
        *,
        fast_pipeline: bool = True,
        output_dir: Optional[Path] = None,
    ) -> Dict:
        """
        一键生成和回测

        Args:
            request: 策略需求描述（如"双均线策略"）
            strategy_name: 策略名称
            start_time: 回测开始日期
            end_time: 回测结束日期
            output_dir: 输出目录（可选，覆盖默认ai/output/ai_runs）

        Returns:
            {
                'success': bool,
                'code': str,            # 生成的代码
                'metrics': dict,        # 回测指标
                'strategy_path': str,   # 策略文件路径
            }
        """
        stage = "init"
        safe_name = sanitize_strategy_name(strategy_name)
        if safe_name != str(strategy_name or "").strip():
            self.logger.info("策略名已规范化: raw=%s safe=%s", strategy_name, safe_name)
        strategy_name = safe_name
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        base_dir = Path(output_dir) if output_dir else self.output_dir
        session_dir = base_dir / f"{timestamp}_{strategy_name}"
        self.logger.info(
            "基础生成开始: name=%s start=%s end=%s fast=%s",
            strategy_name,
            start_time,
            end_time,
            fast_pipeline,
        )
        try:
            # 1. 生成代码（无约束，直接生成）
            session_dir.mkdir(parents=True, exist_ok=True)
            stage = "generate"
            code = self.generator.generate(
                request=request,
                constraints=[],
                iteration=1,
            )

            # 安全校验：阻止危险导入/调用进入执行链路
            stage = "security_check"
            validate_strategy_code_security(code, source=f"basic_generate:{strategy_name}")

            # 2. 验证语法
            stage = "compile"
            compile(code, "<strategy>", "exec")

            # 3. 保存策略
            stage = "save_strategy"
            strategy_path = session_dir / f"{strategy_name}.py"
            strategy_path.write_text(code, encoding='utf-8')

            # 4. 回测
            stage = "backtest"
            merged_df = self.executor.run(
                strategy_path,
                start_time,
                end_time,
                fast_pipeline=fast_pipeline,
            )

            # 5. 计算指标
            stage = "metrics"
            metrics = self.analyzer.compute(merged_df)

            # 6. 保存结果
            stage = "save_result"
            result = {
                'success': True,
                'code': code,
                'metrics': metrics,
                'strategy_path': str(strategy_path),
                'session_dir': str(session_dir),
                'timestamp': datetime.now().isoformat(),
            }

            # 保存到文件
            (session_dir / "result.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2),
                encoding='utf-8'
            )

            self.logger.info(
                "基础生成完成: name=%s return=%s drawdown=%s sharpe=%s",
                strategy_name,
                metrics.get("cum_return"),
                metrics.get("max_drawdown"),
                metrics.get("sharpe_ratio"),
            )
            return result

        except Exception as e:
            self.logger.exception("基础生成失败: stage=%s err=%s", stage, e)
            error_text = f"stage: {stage}\nerror: {e}\n\n{traceback.format_exc()}"
            try:
                session_dir.mkdir(parents=True, exist_ok=True)
                (session_dir / "error.txt").write_text(error_text, encoding="utf-8")
                (session_dir / "request.txt").write_text(request, encoding="utf-8")
                if "code" in locals():
                    (session_dir / f"{strategy_name}_error.py").write_text(
                        code, encoding="utf-8"
                    )
            except Exception:
                pass
            return {
                'success': False,
                'error': str(e),
                'stage': stage,
                'session_dir': str(session_dir),
            }


class VIPIterationEngine:
    """VIP迭代引擎 - VIP用户使用

    功能：
    1. 设定目标和约束
    2. AI自动迭代优化
    3. 满足目标后自动停止
    4. 完整的优化历史追踪
    """

    def __init__(self):
        from ai.iteration_engine import IterationEngine

        cfg = get_config()
        self.client = QwenClient(
            api_key=cfg.ai.api_key,
            model=cfg.ai.model,
            base_url=cfg.ai.base_url,
            timeout_sec=cfg.ai.timeout_sec,
        )
        self.parser = ConstraintParser()
        self.iteration_engine = IterationEngine(
            self.client,
            Path("strategies/templates/template.py"),
            Path(cfg.ai.output_dir),
            temperature=cfg.ai.temperature,
            max_tokens=cfg.ai.max_tokens,
        )
        self.output_dir = Path(cfg.ai.output_dir)
        self.logger = get_logger("ai_vip")

    def optimize_with_constraints(
        self,
        request: str,
        constraints_text: str,
        strategy_name: str,
        max_iters: int,
        start_time: str,
        end_time: str,
        promote_on_success: bool = False,
        update_config: bool = False,
    ) -> Dict:
        """
        根据约束条件进行迭代优化

        Args:
            request: 策略需求描述
            constraints_text: 约束条件（自然语言）
            strategy_name: 策略名称
            max_iters: 最大迭代次数
            start_time: 回测开始日期
            end_time: 回测结束日期
            promote_on_success: 成功后是否提升到builtin
            update_config: 是否更新config.ini

        Returns:
            {
                'success': bool,
                'iterations': int,       # 迭代次数
                'best_metrics': dict,    # 最佳指标
                'final_code': str,       # 最终代码
                'constraints': list,     # 解析的约束
            }
        """
        try:
            safe_name = sanitize_strategy_name(strategy_name)
            if safe_name != str(strategy_name or "").strip():
                self.logger.info("策略名已规范化: raw=%s safe=%s", strategy_name, safe_name)
            strategy_name = safe_name
            self.logger.info(
                "VIP优化开始: name=%s max_iters=%s start=%s end=%s",
                strategy_name,
                max_iters,
                start_time,
                end_time,
            )
            # 1. 解析约束
            constraints = self.parser.parse(constraints_text)

            # 2. 运行迭代引擎
            result = self.iteration_engine.run(
                request=request,
                constraints=constraints,
                max_iters=max_iters,
                start_time=start_time,
                end_time=end_time,
                name_hint=strategy_name,
                fast_pipeline=True,
            )

            # 3. 构建响应
            response = {
                'success': result.success,
                'best_iteration': result.best_iteration,
                'best_metrics': result.best_metrics,
                'total_iterations': len(result.iterations),
                'constraints': [
                    {
                        'metric': c.metric,
                        'op': c.op,
                        'value': c.value,
                    }
                    for c in constraints
                ],
            }

            if result.success and result.final_strategy_path:
                final_code = result.final_strategy_path.read_text(encoding='utf-8')
                response['final_code'] = final_code

                if promote_on_success:
                    self._promote_strategy(result.final_strategy_path, strategy_name)

                if update_config:
                    self._update_config(strategy_name)

            return response

        except Exception as e:
            self.logger.exception("VIP优化失败: %s", e)
            return {
                'success': False,
                'error': str(e),
            }

    def _promote_strategy(self, strategy_path: Path, name: str):
        """提升策略到builtin"""
        safe_name = sanitize_strategy_name(name)
        target = Path("strategies/builtin") / f"{safe_name}.py"
        target.write_text(strategy_path.read_text(encoding="utf-8"), encoding="utf-8")

    def _update_config(self, name: str):
        """更新config.ini"""
        name = sanitize_strategy_name(name)
        cfg_path = Path("config/config.ini")
        lines = cfg_path.read_text(encoding="utf-8").splitlines()
        out = []
        in_strategy = False
        updated = False

        for line in lines:
            if line.strip().startswith("[") and line.strip().endswith("]"):
                in_strategy = line.strip().lower() == "[strategy]"

            if in_strategy and line.strip().startswith("module"):
                out.append(f"module = strategies.builtin.{name}")
                updated = True
            else:
                out.append(line)

        if not updated:
            out.append("")
            out.append("[strategy]")
            out.append(f"module = strategies.builtin.{name}")

        cfg_path.write_text("\n".join(out) + "\n", encoding="utf-8")
