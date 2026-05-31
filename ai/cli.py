"""[可选基础设施] AI策略Agent命令行接口

警告: 本模块属于可选的CLI基础设施
     核心AI功能请直接导入和使用: from ai import IterationEngine

详见: docs/ai/AI_ARCHITECTURE.md
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from config import get_config

from .constraint_parser import ConstraintParser
from .iteration_engine import IterationEngine
from .client_factory import build_llm_client
from .path_utils import sanitize_strategy_name
from .v2_signal_generator import V2SignalGenerator, write_signal_module
from .v2_rule_generator import V2RuleGenerator, write_rule_module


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


def update_v2_rule_config(rule_module: str) -> None:
    """Update config.ini [run].v2_rule_module."""
    cfg_path = Path("config") / "config.ini"
    lines = cfg_path.read_text(encoding="utf-8").splitlines()
    out = []
    in_run = False
    saw_run = False
    updated = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if in_run and not updated:
                out.append(f"v2_rule_module = {rule_module}")
                updated = True
            in_run = stripped.lower() == "[run]"
            saw_run = saw_run or in_run

        if in_run and stripped.startswith("v2_rule_module"):
            out.append(f"v2_rule_module = {rule_module}")
            updated = True
        else:
            out.append(line)

    if in_run and not updated:
        out.append(f"v2_rule_module = {rule_module}")
        updated = True
    if not saw_run:
        out.append("")
        out.append("[run]")
        out.append(f"v2_rule_module = {rule_module}")

    cfg_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"[配置] config.ini已更新: run.v2_rule_module={rule_module}")


def _path_to_module(path: Path) -> str | None:
    try:
        rel = path.resolve().relative_to(Path.cwd().resolve())
    except ValueError:
        return None
    if rel.suffix != ".py":
        return None
    parts = rel.with_suffix("").parts
    if not all(str(part).isidentifier() for part in parts):
        return None
    return ".".join(parts)


def main() -> int:
    """主入口"""
    parser = argparse.ArgumentParser(description="AI策略agent")
    parser.add_argument("--request", help="策略需求（自然语言）")
    parser.add_argument("--request-file", help="从文件读取需求")
    parser.add_argument("--name", default="ai_strategy", help="策略名称")
    parser.add_argument("--max-iters", type=int, help="最大迭代次数")
    parser.add_argument("--start-time", help="回测开始日期 YYYYMMDD")
    parser.add_argument("--end-time", help="回测结束日期 YYYYMMDD")
    parser.add_argument("--clear-outputs", action="store_true", help="清理输出")
    parser.add_argument("--promote", action="store_true", help="成功后提升到builtin")
    parser.add_argument("--update-config", action="store_true", help="更新config.ini")
    parser.add_argument("--optimize", action="store_true", help="启用VIP约束优化模式")
    parser.add_argument("--v2-signal", action="store_true", help="生成 Engine V2 原生 panel 信号策略模块")
    parser.add_argument(
        "--v2-signal-output",
        help="V2 信号策略输出路径，默认 output/ai_runs/v2_signals/<name>.py",
    )
    parser.add_argument(
        "--skip-v2-signal-validation",
        action="store_true",
        help="跳过 V2 信号策略生成后的本地 synthetic 校验",
    )
    parser.add_argument(
        "--v2-signal-validation-json-out",
        help="V2 信号策略生成后 synthetic 校验报告输出路径，默认不落盘",
    )
    parser.add_argument("--v2-rule", action="store_true", help="生成 Engine V2 交易规则模块")
    parser.add_argument(
        "--v2-rule-template-id",
        default="cn_a_share_cash_v1",
        help="Engine V2 基础规则模板 id",
    )
    parser.add_argument(
        "--v2-rule-output",
        help="V2 规则模块输出路径，默认 output/ai_runs/v2_rules/<name>.py",
    )
    parser.add_argument(
        "--skip-v2-rule-validation",
        action="store_true",
        help="跳过 V2 规则生成后的本地 runtime smoke 校验",
    )
    parser.add_argument(
        "--v2-rule-validation-json-out",
        help="V2 规则生成后 smoke 校验报告输出路径，默认不落盘",
    )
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

    # 初始化组件
    try:
        client = build_llm_client(cfg.ai)
    except Exception as e:
        print(f"[错误] 初始化AI客户端失败: {e}")
        return 1

    if args.v2_signal:
        safe_name = sanitize_strategy_name(args.name, default="ai_v2_signal_strategy")
        output_path = (
            Path(args.v2_signal_output)
            if args.v2_signal_output
            else Path(cfg.ai.output_dir) / "v2_signals" / f"{safe_name}.py"
        )
        try:
            generator = V2SignalGenerator(
                client,
                temperature=cfg.ai.temperature,
                max_tokens=cfg.ai.max_tokens,
            )
            result = generator.generate(request, name=safe_name)
            written = write_signal_module(result["code"], output_path)
            validation = None
            if not args.skip_v2_signal_validation:
                from tools.v2_signal_acceptance_matrix import run_signal_acceptance_matrix

                strategy_reference = _path_to_module(written) or str(written)
                validation = run_signal_acceptance_matrix(strategy=strategy_reference)
                if args.v2_signal_validation_json_out:
                    validation_path = Path(args.v2_signal_validation_json_out)
                    validation_path.parent.mkdir(parents=True, exist_ok=True)
                    validation_path.write_text(
                        json.dumps(validation, ensure_ascii=False, indent=2, sort_keys=True),
                        encoding="utf-8",
                    )
        except Exception as e:
            print(f"[错误] V2信号策略生成失败: {e}")
            return 1

        print("[OK] V2信号策略生成完成")
        print(f"  signal_module_path: {written}")
        module_name = _path_to_module(written)
        strategy_reference = module_name or str(written)
        print(f"  STRATEGY_MODULE={strategy_reference}")
        if validation is not None:
            print(
                "  validation: "
                f"completed={validation['summary']['completed']}, "
                f"failed={validation['summary']['failed']}, "
                f"intents={validation['summary']['total_intents']}"
            )
            if args.v2_signal_validation_json_out:
                print(f"  validation_report: {args.v2_signal_validation_json_out}")
        return 0

    if args.v2_rule:
        safe_name = sanitize_strategy_name(args.name, default="ai_v2_rule")
        output_path = (
            Path(args.v2_rule_output)
            if args.v2_rule_output
            else Path(cfg.ai.output_dir) / "v2_rules" / f"{safe_name}.py"
        )
        try:
            generator = V2RuleGenerator(
                client,
                repo_root=cfg.paths.repo_root,
                temperature=cfg.ai.temperature,
                max_tokens=cfg.ai.max_tokens,
            )
            result = generator.generate(
                request,
                template_id=args.v2_rule_template_id,
                owner="ai_cli",
            )
            written = write_rule_module(result["approved_profile"], output_path)
            validation = None
            if not args.skip_v2_rule_validation:
                from tools.v2_rule_acceptance_matrix import run_rule_profile_smoke

                validation = run_rule_profile_smoke(
                    result["approved_profile"],
                    case_id="generated_rule_profile",
                    rule_reference=str(written),
                )
                if args.v2_rule_validation_json_out:
                    validation_path = Path(args.v2_rule_validation_json_out)
                    validation_path.parent.mkdir(parents=True, exist_ok=True)
                    validation_path.write_text(
                        json.dumps(validation, ensure_ascii=False, indent=2, sort_keys=True),
                        encoding="utf-8",
                    )
        except Exception as e:
            print(f"[错误] V2规则生成失败: {e}")
            return 1

        print("[OK] V2规则生成完成")
        print(f"  rule_module_path: {written}")
        print(f"  template_id: {result['approved_profile'].metadata.template_id}")
        print(f"  portfolio_policy: {result['approved_profile'].portfolio.get('policy')}")
        if validation is not None:
            print(
                "  validation: "
                f"orders={validation['order_count']}, "
                f"fills={validation['fill_count']}, "
                f"rejections={validation['rejection_count']}"
            )
            if args.v2_rule_validation_json_out:
                print(f"  validation_report: {args.v2_rule_validation_json_out}")
        module_name = _path_to_module(written)
        rule_reference = module_name or str(written)
        print(f"  V2_RULE_MODULE={rule_reference}")
        if args.update_config:
            update_v2_rule_config(rule_reference)
        return 0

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
