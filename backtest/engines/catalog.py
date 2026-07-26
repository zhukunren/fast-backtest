"""Compatibility facade for the immutable built-in engine registry."""
from .registry import ENGINE_IDS, ENGINE_REGISTRY, compose_engine, engine_registration


__all__ = ["ENGINE_IDS", "ENGINE_REGISTRY", "compose_engine", "engine_registration"]
