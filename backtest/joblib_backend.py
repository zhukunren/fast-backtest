"""
Joblib 后端策略 - 统一的回退逻辑
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable, Optional

logger = logging.getLogger(__name__)
_RECOVERABLE_OS_ERRNOS = {12, 24}  # ENOMEM, EMFILE


@dataclass(frozen=True)
class JoblibBackendError:
    """Joblib 后端错误信息"""
    backend: str
    error_type: str
    message: str
    is_recoverable: bool


class JoblibBackendPolicy:
    """
    Joblib 后端选择策略

    特性：
    1. 基于异常类型的智能回退
    2. 可配置的回退链
    3. 详细的错误日志
    """

    def __init__(
        self,
        *,
        preferred_backend: str = "loky",
        fallback_backends: tuple[str, ...] = ("threading",),
        allow_serial_fallback: bool = True,
    ) -> None:
        self.preferred_backend = preferred_backend
        self.fallback_backends = fallback_backends
        self.allow_serial_fallback = allow_serial_fallback
        self._error_history: list[JoblibBackendError] = []

    def _classify_error(self, backend: str, exc: Exception) -> JoblibBackendError:
        """
        分类 Joblib 错误，判断是否可恢复

        Returns:
            JoblibBackendError 实例
        """
        error_type = type(exc).__name__
        message = str(exc)

        if isinstance(exc, OSError):
            recoverable = is_recoverable_joblib_backend_error(exc)
            if hasattr(exc, "errno") and exc.errno in _RECOVERABLE_OS_ERRNOS:
                error_type = f"{error_type}(errno={exc.errno})"
            return JoblibBackendError(
                backend=backend,
                error_type=error_type,
                message=message,
                is_recoverable=recoverable,
            )

        # ImportError: 依赖缺失，不可恢复
        if isinstance(exc, ImportError):
            return JoblibBackendError(
                backend=backend,
                error_type=error_type,
                message=message,
                is_recoverable=False,
            )

        # 其他异常：保守处理，认为可恢复
        return JoblibBackendError(
            backend=backend,
            error_type=error_type,
            message=message,
            is_recoverable=True,
        )

    def _log_backend_failure(self, error: JoblibBackendError, remaining: tuple[str, ...]) -> None:
        """记录后端失败日志"""
        if remaining:
            logger.warning(
                f"Joblib {error.backend} 初始化失败 ({error.error_type}): {error.message}。"
                f"尝试回退到: {', '.join(remaining)}"
            )
        elif self.allow_serial_fallback:
            logger.warning(
                f"Joblib {error.backend} 初始化失败 ({error.error_type}): {error.message}。"
                f"已回退到串行模式。"
            )
        else:
            logger.error(
                f"Joblib {error.backend} 初始化失败 ({error.error_type}): {error.message}。"
                f"无可用后端，且串行回退已禁用。"
            )

    def execute_with_fallback(
        self,
        *,
        parallel_executor: Callable[[str], object],
        serial_executor: Callable[[], object],
    ) -> object:
        """
        执行并行任务，失败时自动回退

        Args:
            parallel_executor: 并行执行函数，接受 backend 名称
            serial_executor: 串行执行函数（回退选项）

        Returns:
            执行结果

        Raises:
            最后一个后端的异常（如果所有后端都失败且不允许串行回退）
        """
        backends = (self.preferred_backend,) + self.fallback_backends

        for index, backend in enumerate(backends):
            remaining = backends[index + 1:]

            try:
                logger.info(f"使用 Joblib backend: {backend}")
                return parallel_executor(backend)

            except Exception as exc:
                error = self._classify_error(backend, exc)
                self._error_history.append(error)
                self._log_backend_failure(error, remaining)

                # 如果错误不可恢复，直接抛出
                if not error.is_recoverable:
                    logger.error(f"Joblib {backend} 遇到不可恢复错误，停止尝试其他后端。")
                    raise

                # 如果还有后端可尝试，继续循环
                if remaining:
                    continue

                # 所有后端都失败，尝试串行回退
                break

        # 所有并行后端都失败
        if self.allow_serial_fallback:
            logger.warning("所有 Joblib 后端均失败，使用串行模式执行。")
            return serial_executor()

        # 不允许串行回退，抛出最后一个错误
        if self._error_history:
            last_error = self._error_history[-1]
            raise RuntimeError(
                f"所有 Joblib 后端均失败，且串行回退已禁用。"
                f"最后错误: {last_error.backend} - {last_error.error_type}: {last_error.message}"
            )

        raise RuntimeError("Joblib 后端执行失败，原因未知。")

    def get_error_summary(self) -> dict:
        """获取错误历史摘要（用于诊断）"""
        return {
            "preferred_backend": self.preferred_backend,
            "fallback_backends": self.fallback_backends,
            "allow_serial_fallback": self.allow_serial_fallback,
            "errors": [
                {
                    "backend": e.backend,
                    "error_type": e.error_type,
                    "message": e.message,
                    "is_recoverable": e.is_recoverable,
                }
                for e in self._error_history
            ],
        }


def create_joblib_backend_policy(
    *,
    backend_mode: Optional[str] = None,
    price_cache: object | None = None,
) -> JoblibBackendPolicy:
    """
    创建 Joblib 后端策略

    Args:
        backend_mode: 环境变量指定的后端（JOBLIB_BACKEND）
        price_cache: 价格缓存对象（用于判断是否需要 threading）

    Returns:
        JoblibBackendPolicy 实例
    """
    # 如果显式指定了后端，只使用该后端
    if backend_mode and backend_mode.strip():
        backend = backend_mode.strip().lower()
        return JoblibBackendPolicy(
            preferred_backend=backend,
            fallback_backends=(),
            allow_serial_fallback=True,
        )

    # 默认策略：loky -> threading -> serial
    preferred = "loky"
    fallbacks = ("threading",)

    # 如果价格缓存需要 threading，直接使用 threading
    if price_cache is not None and getattr(price_cache, "requires_thread_backend", False):
        preferred = "threading"
        fallbacks = ()

    return JoblibBackendPolicy(
        preferred_backend=preferred,
        fallback_backends=fallbacks,
        allow_serial_fallback=True,
    )


def classify_joblib_backend_error(backend: str, exc: Exception) -> JoblibBackendError:
    """Classify a backend init/runtime error without constructing a runner policy."""
    return JoblibBackendPolicy(preferred_backend=backend, fallback_backends=())._classify_error(backend, exc)


def is_recoverable_joblib_backend_error(exc: Exception) -> bool:
    """Return True when another backend or serial mode is a safe retry."""
    if isinstance(exc, PermissionError):
        return True
    if isinstance(exc, OSError):
        return getattr(exc, "errno", None) in _RECOVERABLE_OS_ERRNOS
    if isinstance(exc, ImportError):
        return False
    return True


__all__ = [
    "JoblibBackendError",
    "JoblibBackendPolicy",
    "classify_joblib_backend_error",
    "create_joblib_backend_policy",
    "is_recoverable_joblib_backend_error",
]
