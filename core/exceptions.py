"""
项目自定义异常定义

为不同的错误场景定义特定异常，便于区分处理和调试
"""


class BacktestError(Exception):
    """回测系统基础异常 - 所有自定义异常的基类"""
    pass


class StrategyError(BacktestError):
    """策略相关错误

    包括：
    - 策略加载失败
    - 策略执行异常
    - 策略参数验证失败
    """
    pass


class DataError(BacktestError):
    """数据相关错误

    包括：
    - 数据加载失败
    - 数据格式错误
    - 数据验证失败
    - 缺少必需列
    """
    pass


class ConfigError(BacktestError):
    """配置相关错误

    包括：
    - 配置文件读取失败
    - 配置参数无效
    - 配置验证失败
    """
    pass


class EngineError(BacktestError):
    """回测引擎错误

    包括：
    - 回测执行异常
    - 信号处理失败
    - 交易构建失败
    - 指标计算异常
    """
    pass


class SignalError(EngineError):
    """信号处理特定错误"""
    pass


class TradeError(EngineError):
    """交易构建特定错误"""
    pass


class MetricsError(EngineError):
    """指标计算特定错误"""
    pass


class DataFormatError(DataError):
    """数据格式特定错误"""

    def __init__(self, message: str, missing_columns=None, invalid_columns=None):
        super().__init__(message)
        self.missing_columns = missing_columns or []
        self.invalid_columns = invalid_columns or []


class StrategyLoadError(StrategyError):
    """策略加载特定错误"""

    def __init__(self, message: str, module_path=None):
        super().__init__(message)
        self.module_path = module_path


class StrategyExecutionError(StrategyError):
    """策略执行特定错误"""

    def __init__(self, message: str, stock_code=None, trade_date=None):
        super().__init__(message)
        self.stock_code = stock_code
        self.trade_date = trade_date


class ValidationError(BacktestError):
    """数据或配置验证错误"""

    def __init__(self, message: str, errors=None):
        super().__init__(message)
        self.errors = errors or []
