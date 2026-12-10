"""Historical Web import for enabling process-wide JIT sharing."""

from core.numerics.jit_dispatch import enable_shared_jit_dispatchers as install_shared_jit_dispatchers

__all__ = ["install_shared_jit_dispatchers"]
