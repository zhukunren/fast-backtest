from unittest.mock import patch

import pytest

from tests_support import library_owners as owners


def test_patch_restores_real_owner_after_failure():
    original = owners.library_runtime._run_single

    def replacement():
        return None

    with pytest.raises(RuntimeError):
        with pytest.MonkeyPatch.context() as mp:
            owners.patch_library(mp, "_run_single", replacement)
            assert owners.library_runtime._run_single is replacement
            raise RuntimeError("fixture failed")
    assert owners.library_runtime._run_single is original


def test_root_patch_restores_distinct_and_absent_module_attributes():
    with pytest.MonkeyPatch.context() as setup:
        setup.setattr(owners.library_metadata, "LIBRARY_ROOT", "metadata-original")
        setup.setattr(owners.library_runtime, "LIBRARY_ROOT", "runtime-original", raising=False)
        setup.delattr(owners.library_cache, "LIBRARY_ROOT", raising=False)
        with pytest.MonkeyPatch.context() as mp:
            owners.patch_library(mp, "LIBRARY_ROOT", "temporary-root")
            assert owners.library_cache.LIBRARY_ROOT == "temporary-root"
            assert owners.library_runtime.LIBRARY_ROOT == "temporary-root"
        assert owners.library_metadata.LIBRARY_ROOT == "metadata-original"
        assert owners.library_runtime.LIBRARY_ROOT == "runtime-original"
        assert not hasattr(owners.library_cache, "LIBRARY_ROOT")


def test_proxy_patch_is_rejected_before_mutating_any_owner():
    original = owners.library_runtime._run_single
    with pytest.raises(AttributeError):
        with patch.object(owners.library, "_run_single", lambda: None):
            pass
    assert owners.library_runtime._run_single is original
