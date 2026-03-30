"""[可选基础设施] 日志系统 - 专业的多层次日志管理

警告: 本模块属于可选的日志基础设施
     如需基础日志，推荐使用Python标准库: import logging

详见: docs/ai/AI_ARCHITECTURE.md
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from core.runtime_layout import get_ai_log_root


def _resolve_log_dir(log_dir: Optional[Path]) -> Path:
    if log_dir is not None:
        return Path(log_dir)
    env_dir = os.environ.get("AI_LOG_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return get_ai_log_root()

# 日志级别颜色定义（仅在终端输出）
class ColoredFormatter(logging.Formatter):
    """带颜色的日志格式化器"""

    COLORS = {
        'DEBUG': '\033[36m',      # 青色
        'INFO': '\033[32m',       # 绿色
        'WARNING': '\033[33m',    # 黄色
        'ERROR': '\033[31m',      # 红色
        'CRITICAL': '\033[41m',   # 红色背景
    }

    RESET = '\033[0m'

    def format(self, record):
        if sys.stdout.isatty():
            levelname = record.levelname
            if levelname in self.COLORS:
                record.levelname = f"{self.COLORS[levelname]}{levelname}{self.RESET}"
            record.msg = f"{self.COLORS.get(record.levelname, '')}{record.msg}{self.RESET}"
        return super().format(record)


class AIStrategyLogger:
    """AI策略生成系统的日志管理器"""

    def __init__(self, name: str = "ai_strategy", log_dir: Optional[Path] = None):
        """
        初始化日志系统

        Args:
            name: 日志器名称
            log_dir: 日志目录（如果为None则使用 output/logs/ai）
        """
        self.name = name
        self.log_dir = _resolve_log_dir(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)

        # 创建logger
        self.logger = logging.getLogger(name)
        self.logger.setLevel(logging.DEBUG)

        # 清除已有的处理器
        self.logger.handlers.clear()

        # 1. 文件日志 - 所有消息 (DEBUG级别)
        self._setup_file_handler()

        # 2. 控制台日志 - INFO及以上
        self._setup_console_handler()

        # 3. 错误文件 - 只有ERROR及以上
        self._setup_error_handler()

        # 4. JSON日志 - 结构化日志
        self._setup_json_handler()

    def _setup_file_handler(self):
        """设置主文件日志处理器（带旋转）"""
        log_file = self.log_dir / f"{self.name}.log"

        # 旋转日志处理器：单个日志文件最大100MB，保留5个备份
        handler = logging.handlers.RotatingFileHandler(
            log_file,
            maxBytes=100 * 1024 * 1024,  # 100MB
            backupCount=5,
            encoding='utf-8'
        )
        handler.setLevel(logging.DEBUG)

        formatter = logging.Formatter(
            '[%(asctime)s] [%(levelname)8s] [%(name)s] - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        handler.setFormatter(formatter)
        self.logger.addHandler(handler)

    def _setup_console_handler(self):
        """设置控制台日志处理器"""
        handler = logging.StreamHandler(sys.stdout)
        handler.setLevel(logging.INFO)

        formatter = ColoredFormatter(
            '[%(asctime)s] [%(levelname)8s] - %(message)s',
            datefmt='%H:%M:%S'
        )
        handler.setFormatter(formatter)
        self.logger.addHandler(handler)

    def _setup_error_handler(self):
        """设置错误日志处理器"""
        error_file = self.log_dir / f"{self.name}_error.log"

        handler = logging.handlers.RotatingFileHandler(
            error_file,
            maxBytes=50 * 1024 * 1024,  # 50MB
            backupCount=3,
            encoding='utf-8'
        )
        handler.setLevel(logging.ERROR)

        formatter = logging.Formatter(
            '[%(asctime)s] [%(levelname)s] - %(message)s\n'
            'File: %(pathname)s:%(lineno)d\n'
            'Function: %(funcName)s\n',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        handler.setFormatter(formatter)
        self.logger.addHandler(handler)

    def _setup_json_handler(self):
        """设置JSON结构化日志处理器"""
        json_file = self.log_dir / f"{self.name}_structured.jsonl"

        handler = logging.handlers.RotatingFileHandler(
            json_file,
            maxBytes=50 * 1024 * 1024,
            backupCount=3,
            encoding='utf-8'
        )
        handler.setLevel(logging.INFO)

        class JSONFormatter(logging.Formatter):
            def format(self, record):
                log_data = {
                    'timestamp': datetime.now(timezone.utc).isoformat(),
                    'level': record.levelname,
                    'logger': record.name,
                    'message': record.getMessage(),
                    'module': record.module,
                    'function': record.funcName,
                    'line': record.lineno,
                }
                if record.exc_info:
                    log_data['exception'] = self.formatException(record.exc_info)
                return json.dumps(log_data, ensure_ascii=False)

        handler.setFormatter(JSONFormatter())
        self.logger.addHandler(handler)

    # 日志方法
    def debug(self, msg: str, *args, **kwargs):
        """调试日志"""
        self.logger.debug(msg, *args, **kwargs)

    def info(self, msg: str, *args, **kwargs):
        """信息日志"""
        self.logger.info(msg, *args, **kwargs)

    def warning(self, msg: str, *args, **kwargs):
        """警告日志"""
        self.logger.warning(msg, *args, **kwargs)

    def error(self, msg: str, *args, **kwargs):
        """错误日志"""
        self.logger.error(msg, *args, **kwargs)

    def critical(self, msg: str, *args, **kwargs):
        """严重错误日志"""
        self.logger.critical(msg, *args, **kwargs)

    def exception(self, msg: str, *args, **kwargs):
        """异常日志（自动包含堆栈信息）"""
        self.logger.exception(msg, *args, **kwargs)

    # 上下文管理器
    def __enter__(self):
        self.info(f"{'='*60} 开始执行 {'='*60}")
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type:
            self.exception(f"执行出错: {exc_val}")
            self.info(f"{'='*60} 执行失败 {'='*60}")
        else:
            self.info(f"{'='*60} 执行完成 {'='*60}")
        return False


class IterationLogger:
    """迭代过程日志记录器"""

    def __init__(self, base_logger: AIStrategyLogger):
        self.logger = base_logger.logger
        self.iterations = []

    def log_iteration_start(self, iteration_num: int, max_iters: int):
        """记录迭代开始"""
        self.logger.info(f"开始迭代 {iteration_num}/{max_iters}")

    def log_code_generated(self, iteration_num: int, code_lines: int):
        """记录代码生成完成"""
        self.logger.debug(f"迭代 {iteration_num}: 代码生成完成 ({code_lines} 行)")

    def log_syntax_validated(self, iteration_num: int):
        """记录语法验证完成"""
        self.logger.debug(f"迭代 {iteration_num}: 语法验证通过")

    def log_backtest_start(self, iteration_num: int):
        """记录回测开始"""
        self.logger.debug(f"迭代 {iteration_num}: 开始回测")

    def log_backtest_complete(self, iteration_num: int, metrics: dict):
        """记录回测完成"""
        self.logger.info(
            f"迭代 {iteration_num} 回测完成: "
            f"收益={metrics.get('cum_return', 0):.2%}, "
            f"回撤={metrics.get('max_drawdown', 0):.2%}, "
            f"夏普={metrics.get('sharpe_ratio', 0):.2f}"
        )

    def log_constraints_check(self, iteration_num: int, met: bool, failures: list):
        """记录约束检查"""
        if met:
            self.logger.info(f"迭代 {iteration_num}: 所有约束满足!")
        else:
            self.logger.warning(f"迭代 {iteration_num}: 约束未满足:")
            for failure in failures:
                self.logger.warning(f"  - {failure}")


class SessionLogger:
    """会话级别日志记录"""

    def __init__(self, session_dir: Path):
        self.session_dir = session_dir
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.log_file = session_dir / "session.log"
        self.logger = logging.getLogger(f"session_{session_dir.name}")

        # 只使用文件处理器
        handler = logging.FileHandler(self.log_file, encoding='utf-8')
        handler.setLevel(logging.DEBUG)
        formatter = logging.Formatter(
            '[%(asctime)s] [%(levelname)s] %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        handler.setFormatter(formatter)
        self.logger.addHandler(handler)
        self.logger.setLevel(logging.DEBUG)

    def save_config(self, config: dict):
        """保存配置信息"""
        config_file = self.session_dir / "config.json"
        config_file.write_text(
            json.dumps(config, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )
        self.logger.info(f"配置已保存: {config_file}")

    def save_metrics(self, iteration: int, metrics: dict):
        """保存指标"""
        metrics_file = self.session_dir / f"metrics_iter_{iteration:03d}.json"
        metrics_file.write_text(
            json.dumps(metrics, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )

    def get_summary(self) -> str:
        """获取日志摘要"""
        return self.log_file.read_text(encoding='utf-8')


# 全局日志实例
_global_logger = None
_LOGGER_CACHE: dict[str, AIStrategyLogger] = {}


def get_logger(name: str = "ai_strategy", *, log_dir: Optional[Path] = None) -> AIStrategyLogger:
    """获取日志实例（按名称缓存）"""
    cached = _LOGGER_CACHE.get(name)
    if cached is not None:
        return cached
    logger = AIStrategyLogger(name, log_dir=log_dir)
    _LOGGER_CACHE[name] = logger
    global _global_logger
    if _global_logger is None and name == "ai_strategy":
        _global_logger = logger
    return logger


def set_logger(logger: AIStrategyLogger):
    """设置全局日志实例"""
    global _global_logger
    _global_logger = logger
    _LOGGER_CACHE[logger.name] = logger
