"""
日志系统使用示例
"""

from pathlib import Path
from ai.logger import AIStrategyLogger, IterationLogger, SessionLogger, get_logger
from ai.log_viewer import LogViewer


def example_1_basic_logging():
    """示例1: 基本日志使用"""
    print("\n" + "="*70)
    print("示例1: 基本日志使用")
    print("="*70)

    logger = get_logger("example1")

    logger.debug("这是一条DEBUG日志")
    logger.info("这是一条INFO日志")
    logger.warning("这是一条WARNING日志")
    logger.error("这是一条ERROR日志")

    print("\n日志已保存到: ai/output/logs/")
    print("查看日志: python -m ai.log_viewer --read ai_strategy.log")


def example_2_iteration_logging():
    """示例2: 迭代日志"""
    print("\n" + "="*70)
    print("示例2: 迭代日志")
    print("="*70)

    main_logger = AIStrategyLogger("example2")
    iter_logger = IterationLogger(main_logger)

    for i in range(1, 4):
        iter_logger.log_iteration_start(i, 3)

        # 模拟代码生成
        iter_logger.log_code_generated(i, 500 + i * 10)

        # 模拟语法验证
        iter_logger.log_syntax_validated(i)

        # 模拟回测
        iter_logger.log_backtest_start(i)

        metrics = {
            'cum_return': 0.2 + i * 0.1,
            'max_drawdown': 0.15 - i * 0.02,
            'sharpe_ratio': 1.5 + i * 0.2,
        }
        iter_logger.log_backtest_complete(i, metrics)

        # 模拟约束检查
        met = i >= 3  # 第3次满足
        failures = [] if met else [f"cum_return={metrics['cum_return']:.2%} < 0.50"]
        iter_logger.log_constraints_check(i, met, failures)

    print("\n迭代日志已保存")
    print("查看日志: python -m ai.log_viewer --read ai_strategy.log")


def example_3_context_manager():
    """示例3: 使用上下文管理器"""
    print("\n" + "="*70)
    print("示例3: 使用上下文管理器")
    print("="*70)

    logger = AIStrategyLogger("example3")

    try:
        with logger:
            logger.info("开始执行任务")
            logger.info("处理数据...")
            logger.info("执行成功")
    except Exception as e:
        logger.exception("执行失败")

    print("\n上下文日志已保存")


def example_4_session_logging():
    """示例4: 会话日志"""
    print("\n" + "="*70)
    print("示例4: 会话日志")
    print("="*70)

    session_dir = Path("ai/output/ai_runs/example_session")
    session_logger = SessionLogger(session_dir)

    # 保存配置
    config = {
        'request': '收益率>50%,回撤<15%',
        'max_iters': 5,
        'strategy_name': 'example_strategy',
        'timestamp': '2025-01-20 10:30:45',
    }
    session_logger.save_config(config)

    # 保存多个迭代的指标
    for i in range(1, 4):
        metrics = {
            'iteration': i,
            'cum_return': 0.2 + i * 0.1,
            'max_drawdown': 0.15,
            'sharpe_ratio': 1.5 + i * 0.2,
            'execution_time': 25 + i * 5,
        }
        session_logger.save_metrics(i, metrics)

    session_logger.logger.info("会话完成")

    print(f"会话日志已保存到: {session_dir}")
    print(f"查看摘要:")
    print(session_logger.get_summary())


def example_5_log_viewer():
    """示例5: 日志查看工具"""
    print("\n" + "="*70)
    print("示例5: 日志查看工具")
    print("="*70)

    viewer = LogViewer()

    # 列出日志文件
    print("\n日志文件:")
    files = viewer.list_log_files()
    for f in files:
        print(f"  - {f}")

    # 统计信息
    print("\n日志统计:")
    stats = viewer.get_log_statistics()
    for key, value in stats.items():
        print(f"  {key}: {value}")

    # 按级别筛选
    print("\n最近的WARNING日志:")
    warnings = viewer.filter_logs_by_level("WARNING", lines=5)
    if warnings:
        print(warnings)
    else:
        print("  (无WARNING日志)")


def example_6_exception_logging():
    """示例6: 异常日志"""
    print("\n" + "="*70)
    print("示例6: 异常日志")
    print("="*70)

    logger = AIStrategyLogger("example6")

    try:
        x = 1 / 0  # 模拟异常
    except Exception as e:
        logger.exception("计算过程中发生异常")

    print("\n异常日志已保存到: ai/output/logs/example6_error.log")


def run_all_examples():
    """运行所有示例"""
    print("\n\n")
    print("╔" + "="*68 + "╗")
    print("║" + " "*20 + "日志系统使用示例" + " "*32 + "║")
    print("╚" + "="*68 + "╝")

    example_1_basic_logging()
    example_2_iteration_logging()
    example_3_context_manager()
    example_4_session_logging()
    example_5_log_viewer()
    example_6_exception_logging()

    print("\n" + "="*70)
    print("所有示例完成!")
    print("="*70)
    print("\n接下来可以:")
    print("  1. 查看日志: python -m ai.log_viewer --read ai_strategy.log")
    print("  2. 查看统计: python -m ai.log_viewer --stats")
    print("  3. 按级别筛选: python -m ai.log_viewer --level ERROR")
    print("  4. 导出日志: python -m ai.log_viewer --export logs.json --format json")
    print("\n更多信息请阅读: ai/LOGGING_GUIDE.md")
    print()


if __name__ == "__main__":
    run_all_examples()
