from __future__ import annotations

from config.config_cache import create_config_cache


def test_config_cache_introspection_tracks_replacement_and_staleness() -> None:
    cache = create_config_cache()

    assert cache.peek() is None
    assert cache.is_stale(fingerprint_loader=lambda: "fingerprint-a") is True

    assert cache.replace(
        "configured",
        fingerprint_loader=lambda: "fingerprint-a",
    ) is None
    assert cache.peek() == "configured"
    assert cache.is_stale(fingerprint_loader=lambda: "fingerprint-a") is False
    assert cache.is_stale(fingerprint_loader=lambda: "fingerprint-b") is True

    assert cache.replace(None) == "configured"
    assert cache.peek() is None
