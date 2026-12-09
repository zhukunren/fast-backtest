from __future__ import annotations

import json
from pathlib import Path

import pytest

from projects.paper_q2_study.__main__ import main
from tools.paper_q2_study import build_jss_materials, review_statistics, review_tables


def test_jss_recompute_uses_the_review_package_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    directory = tmp_path / "review"
    directory.mkdir()
    monkeypatch.chdir(tmp_path)
    calls = []
    monkeypatch.setattr(review_statistics, "reproduce", calls.append)

    assert main(["recompute", "--directory", "review"]) == 0

    assert calls == [directory.resolve()]


def test_jss_assets_use_recomputed_values_and_frozen_protocol(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = {"points": {"replication": {}}}
    protocol = {"budget_replay": {"cost_ratios": [1]}}
    (tmp_path / "protocols").mkdir()
    (tmp_path / "recomputed.json").write_text(json.dumps(result), encoding="utf-8")
    (tmp_path / "protocols/replication.json").write_text(json.dumps(protocol), encoding="utf-8")
    calls = []
    monkeypatch.setattr(review_tables, "render_tables", lambda *args: calls.append(args))
    monkeypatch.setattr(review_tables, "render_figures", lambda *args: calls.append(args))

    assert main(["assets", "--directory", str(tmp_path)]) == 0

    assert calls == [(result, tmp_path.resolve() / "tables"), (result, protocol, tmp_path.resolve())]


def test_jss_review_bundle_uses_the_selected_destination(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    calls = []
    monkeypatch.setattr(build_jss_materials, "build", calls.append)

    assert main(["review-bundle", "--output", "review.zip"]) == 0

    assert calls == [tmp_path.resolve() / "review.zip"]
