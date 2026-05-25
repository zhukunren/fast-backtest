from __future__ import annotations

from pathlib import Path

import pytest

from app.engine_v2_rule_loader import load_engine_v2_rule_profile
from core.exceptions import ConfigurationError


pytestmark = pytest.mark.unit


def test_load_engine_v2_rule_profile_accepts_single_file_template() -> None:
    repo_root = Path(__file__).resolve().parents[1]

    profile = load_engine_v2_rule_profile(
        "strategies.templates.v2_rule_template",
        repo_root=repo_root,
    )

    assert profile.metadata.template_id == "user_v2_rule_template"
    assert profile.metadata.runtime_scope == "long_only"
    assert profile.portfolio["policy"] == "topn_equal_weight"


def test_load_engine_v2_rule_profile_rejects_signal_strategy_module() -> None:
    repo_root = Path(__file__).resolve().parents[1]

    with pytest.raises(ConfigurationError, match="looks like a signal strategy file"):
        load_engine_v2_rule_profile("strategies.templates.template", repo_root=repo_root)
