from __future__ import annotations

import difflib
import hashlib
import json
import random
from pathlib import Path

import pytest

from strategies import static_check

INDEPENDENT_SOURCE = """
from strategies.api import BaseStrategy

STRATEGY_META = {
    "execution_mode": "panel",
    "independence": {
        "signal_family": "new_breakout_family",
        "research_basis": "raw_market_data",
    },
}

def build_signal_logic(close):
    score = close.pct_change(5).fillna(0.0)
    buy_signal = score.gt(0.03) & close.gt(close.rolling(20).mean())
    sell_signal = score.lt(-0.02) | close.lt(close.rolling(10).mean())
    candidate_priority = score.rank(pct=True)
    return buy_signal, sell_signal, candidate_priority

class Strategy(BaseStrategy):
    def compute_features(self, panel):
        return panel

    def compute_signals(self, panel):
        return panel
"""


def test_reference_scan_rejects_completed_signal_logic_reuse(tmp_path: Path) -> None:
    target = tmp_path / "new_strategy.py"
    reference = tmp_path / "completed_strategy.py"
    target.write_text(INDEPENDENT_SOURCE, encoding="utf-8")
    reference.write_text(
        INDEPENDENT_SOURCE.replace("new_breakout_family", "completed_breakout_family"), encoding="utf-8"
    )

    report = static_check.check_strategy_files(
        (target,), enforce_independence=True, independence_reference_paths=(reference,)
    )

    assert report["ok"] is False
    assert "completed_strategy_cluster_reuse" in {issue["code"] for issue in report["independence_issues"]}
    assert report["independence_reference_count"] == 1


@pytest.mark.parametrize("common", [45, 46, 47, 50])
def test_similarity_prefilter_preserves_threshold_boundary(common: int) -> None:
    left = tuple(f"node-{index}" for index in range(50))
    right = left[:common] + tuple(f"other-{index}" for index in range(50 - common))
    matcher = difflib.SequenceMatcher(None, left, right, autojunk=False)

    score = static_check._similarity_at_threshold(matcher)

    assert score == (common / 50 if common >= 46 else None)


def test_similarity_prefilter_matches_exact_scores_with_reused_reference() -> None:
    rng = random.Random(20261020)
    reference = tuple(rng.choice("abcdef") for _ in range(120))
    matcher = difflib.SequenceMatcher(None, (), reference, autojunk=False)
    candidates = [reference, reference[::-1], reference[:40], reference * 3]
    candidates.extend(
        tuple(value if rng.random() < 0.95 else rng.choice("abcdef") for value in reference) for _ in range(60)
    )
    for candidate in candidates:
        exact = difflib.SequenceMatcher(None, candidate, reference, autojunk=False).ratio()
        matcher.set_seq1(candidate)
        assert static_check._similarity_at_threshold(matcher) == (
            exact if exact >= static_check.STRATEGY_CLUSTER_SIMILARITY_LIMIT else None
        )


def test_reference_prefilter_preserves_family_errors_and_unreadable_warnings(tmp_path: Path) -> None:
    target = tmp_path / "target.py"
    shared = tmp_path / "a_shared.py"
    broken = tmp_path / "b_broken.py"
    missing = tmp_path / "c_missing.py"
    target.write_text(INDEPENDENT_SOURCE, encoding="utf-8")
    shared.write_text(INDEPENDENT_SOURCE, encoding="utf-8")
    broken.write_text("def incomplete(", encoding="utf-8")

    report = static_check.check_strategy_files(
        (target,), enforce_independence=True, independence_reference_paths=(missing, broken, shared)
    )

    assert report["independence_reference_count"] == 1
    assert [issue["code"] for issue in report["independence_issues"]] == [
        "completed_strategy_signal_family_reuse",
        "completed_strategy_cluster_reuse",
        "independence_reference_unavailable",
        "independence_reference_unavailable",
    ]


def test_cli_reference_discovery_excludes_the_published_target_itself() -> None:
    from core.strategy_catalog import PUBLISHED_STRATEGIES, published_source

    target = Path("strategy_library/generated/codex_2021_now_intraday_repair_reclaim_3x2.py")
    published = published_source(PUBLISHED_STRATEGIES / target.stem)
    assert published is not None and published.read_bytes() == target.read_bytes()
    references = static_check._repository_independence_references((target,))
    assert target.resolve() not in {path.resolve() for path in references}
    assert published not in {path.resolve() for path in references}


def test_reference_discovery_retains_independent_or_changed_publication_sources(tmp_path, monkeypatch) -> None:
    library = tmp_path / "strategy_library"
    original = library / "generated/authoring_name.py"
    original.parent.mkdir(parents=True)
    content = INDEPENDENT_SOURCE.encode()
    original.write_bytes(content)
    published = library / "published/publication_name/strategy.py"
    independent = library / "published/independent/strategy.py"
    for source in (published, independent):
        source.parent.mkdir(parents=True)
        source.write_bytes(content)
        source.with_name("config.ini").write_text("[strategy]\nmodule = strategy.py\n", encoding="utf-8")
    description = {
        "source": {
            "original_file": "strategy_library/generated/authoring_name.py",
            "sha256": hashlib.sha256(content).hexdigest(),
        }
    }
    published.with_name("strategy_description.json").write_text(json.dumps(description), encoding="utf-8")
    monkeypatch.setattr(static_check, "REPOSITORY_ROOT", tmp_path)
    monkeypatch.setattr(static_check, "INDEPENDENCE_REFERENCE_ROOTS", (original.parent, library / "published"))

    for target in (original, published):
        assert static_check._repository_independence_references((target,)) == (independent,)

    published.write_bytes(content + b"\n# changed after migration\n")
    assert set(static_check._repository_independence_references((original,))) == {independent, published}


@pytest.mark.parametrize("include_web_variants", [False, True])
def test_unified_sources_keep_the_authoring_independence_gate(include_web_variants: bool) -> None:
    names = (
        "codex_2021_now_post_burst_flag_reclaim_3x2",
        "codex_2021_now_breadth_rotation_leaders_3x2",
        "codex_2021_now_index_confirmed_acceleration_3x2",
    )
    variants = ("codex_2021_now_intraday_repair_reclaim_3x2", "codex_2021_now_trend_pullback_reentry_3x2")
    if include_web_variants:
        names += variants
    paths = tuple(Path("strategy_library/generated") / f"{name}.py" for name in names)
    report = static_check.check_strategy_files(
        paths,
        enforce_independence=True,
        independence_reference_paths=static_check._repository_independence_references(paths),
    )
    if include_web_variants:
        # The two chosen Web versions share a signal cluster. Publishing existing results
        # must not qualify this set as five independently authored new strategies.
        assert report["ok"] is False
        assert [issue["code"] for issue in report["independence_issues"]] == ["strategy_cluster_variant"]
        assert all(name in report["independence_issues"][0]["message"] for name in variants)
        assert all(entry["ok"] for entry in report["reports"])
    else:
        assert report["ok"] is True
