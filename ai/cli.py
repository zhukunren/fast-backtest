"""[可选基础设施] AI策略Agent命令行接口

警告: 本模块属于可选的CLI基础设施
     核心AI功能请直接导入和使用: from ai import IterationEngine

详见: docs/ai/AI_ARCHITECTURE.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from config import get_config

from .constraint_parser import ConstraintParser
from .iteration_engine import IterationEngine
from .client_factory import build_llm_client
from .path_utils import sanitize_strategy_name


def promote_strategy(src: Path, name: str) -> Path:
    """提升策略到builtin"""
    safe_name = sanitize_strategy_name(name)
    target = Path("strategies") / "builtin" / f"{safe_name}.py"
    target.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"[提升] {target}")
    return target


def update_config(module_path: str) -> None:
    """更新config.ini"""
    cfg_path = Path("config") / "config.ini"
    lines = cfg_path.read_text(encoding="utf-8").splitlines()
    out = []
    in_strategy = False
    updated = False

    for line in lines:
        if line.strip().startswith("[") and line.strip().endswith("]"):
            in_strategy = line.strip().lower() == "[strategy]"

        if in_strategy and line.strip().startswith("module"):
            out.append(f"module = {module_path}")
            updated = True
        else:
            out.append(line)

    if not updated:
        out.append("")
        out.append("[strategy]")
        out.append(f"module = {module_path}")

    cfg_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"[配置] config.ini已更新: {module_path}")


def main() -> int:
    """主入口"""
    parser = argparse.ArgumentParser(description="AI策略agent")
    parser.add_argument("--request", help="策略需求（自然语言）")
    parser.add_argument("--request-file", help="从文件读取需求")
    parser.add_argument("--name", default="ai_strategy", help="策略名称")
    parser.add_argument("--max-iters", type=int, help="最大迭代次数")
    parser.add_argument("--start-time", help="回测开始日期 YYYYMMDD")
    parser.add_argument("--end-time", help="回测结束日期 YYYYMMDD")
    parser.add_argument("--fast-pipeline", action="store_true", help="强制快速模式")
    parser.add_argument("--clear-outputs", action="store_true", help="清理输出")
    parser.add_argument("--promote", action="store_true", help="成功后提升到builtin")
    parser.add_argument("--update-config", action="store_true", help="更新config.ini")
    parser.add_argument("--optimize", action="store_true", help="启用VIP约束优化模式")
    parser.add_argument(
        "--candidate-count",
        type=int,
        help="每轮候选数（默认使用配置 ai.candidates_per_iter）",
    )
    parser.add_argument(
        "--candidate-gen-workers",
        type=int,
        help="候选并发生成线程数（默认使用配置 ai.candidate_gen_workers）",
    )

    args = parser.parse_args()

    # 读取需求
    if args.request:
        request = args.request
    elif args.request_file:
        request = Path(args.request_file).read_text(encoding="utf-8")
    elif not sys.stdin.isatty():
        request = sys.stdin.read()
    else:
        print("错误: 需要提供 --request, --request-file 或从stdin输入")
        return 1

    # 加载配置
    cfg = get_config()

    # 参数覆盖
    max_iters = args.max_iters or cfg.ai.max_iters
    start_time = args.start_time or cfg.backtest.start_time
    end_time = args.end_time or cfg.backtest.end_time
    fast_pipeline = args.fast_pipeline or cfg.run.fast_pipeline

    # 初始化组件
    try:
        client = build_llm_client(cfg.ai)
    except Exception as e:
        print(f"[错误] 初始化AI客户端失败: {e}")
        return 1

    if args.optimize:
        # 解析约束（VIP优化）
        parser_obj = ConstraintParser()
        try:
            constraints = parser_obj.parse(request)
        except ValueError as e:
            print(f"[错误] {e}")
            return 1

        # 创建引擎
        template_path = Path("strategies") / "templates" / "template.py"
        output_dir = Path(cfg.ai.output_dir)
        engine = IterationEngine(
            client,
            template_path,
            output_dir,
            temperature=cfg.ai.temperature,
            max_tokens=cfg.ai.max_tokens,
        )

        # 运行
        result = engine.run(
            request,
            constraints,
            max_iters,
            start_time,
            end_time,
            name_hint=args.name,
            fast_pipeline=fast_pipeline,
            candidate_count=args.candidate_count,
            candidate_gen_workers=args.candidate_gen_workers,
        )

        # 后处理
        if result.success and result.final_strategy_path:
            if args.promote:
                promoted = promote_strategy(result.final_strategy_path, args.name)
                if args.update_config:
                    update_config(f"strategies.builtin.{promoted.stem}")

        return 0 if result.success else 1

    from .dual_ai_engine import BasicAIEngine

    engine = BasicAIEngine()
    result = engine.generate_and_backtest(
        request=request,
        strategy_name=args.name,
        start_time=start_time,
        end_time=end_time,
        fast_pipeline=fast_pipeline,
    )

    if result.get("success"):
        metrics = result.get("metrics") or {}
        print("[OK] 生成完成")
        for key in ["cum_return", "max_drawdown", "sharpe_ratio", "win_rate"]:
            if key in metrics:
                val = metrics[key]
                if key in ["cum_return", "max_drawdown", "win_rate"]:
                    print(f"  {key}: {val:.2%}")
                else:
                    print(f"  {key}: {val:.2f}")

        if args.promote and result.get("strategy_path"):
            promoted = promote_strategy(Path(result["strategy_path"]), args.name)
            if args.update_config:
                update_config(f"strategies.builtin.{promoted.stem}")

        return 0

    print(f"[错误] {result.get('error')}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
