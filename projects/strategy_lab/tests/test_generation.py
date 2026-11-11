from __future__ import annotations

import json
import sqlite3
from importlib.resources import files

import pytest

from strategy_lab.generation import generate, read_batch
from strategy_lab.program import BatchProgram


def source_file(tmp_path, template="panel"):
    path = tmp_path / "source.py"
    path.write_text(
        files("strategy_lab").joinpath("templates", f"{template}_batch.py").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return path


def records(directory):
    with sqlite3.connect(directory / "candidates.sqlite") as connection:
        return list(
            connection.execute(
                "SELECT candidate_id,feature_group,parameters_json,proposal_index FROM candidates ORDER BY seq"
            )
        )


def test_streamed_generation_resumes_exactly_without_duplicate_candidates(tmp_path):
    source = source_file(tmp_path)
    first = generate(source, tmp_path / "interrupted", count=60, seed=42, max_proposals=17)
    assert first["status"] == "interrupted" and first["counts"]["accepted"] == 17
    resumed = generate(source, tmp_path / "interrupted", count=60, seed=42, resume=True)
    complete = generate(source, tmp_path / "complete", count=60, seed=42)
    assert resumed["status"] == complete["status"] == "completed"
    assert records(tmp_path / "interrupted") == records(tmp_path / "complete")
    assert len({row[0] for row in records(tmp_path / "complete")}) == 60
    assert len({row[1] for row in records(tmp_path / "complete")}) == 4
    with pytest.raises(ValueError, match="changed"):
        generate(source, tmp_path / "interrupted", count=60, seed=43, resume=True)


def test_bijective_enumeration_covers_the_entire_grid(tmp_path):
    program = BatchProgram(source_file(tmp_path))
    proposals = [json.dumps(program.proposal(i, seed=7), sort_keys=True) for i in range(program.capacity)]
    assert len(set(proposals)) == program.capacity == 80
    assert proposals != [json.dumps(program.proposal(i, seed=8), sort_keys=True) for i in range(program.capacity)]


def test_capacity_and_frozen_source_fail_closed(tmp_path):
    source = source_file(tmp_path)
    with pytest.raises(ValueError, match="capacity"):
        generate(source, tmp_path / "too_many", count=81)
    generate(source, tmp_path / "batch", count=4)
    frozen = tmp_path / "batch" / "batch_source.py"
    frozen.write_text(frozen.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    with pytest.raises(ValueError, match="identity"):
        read_batch(tmp_path / "batch")


def test_constraint_exhaustion_is_not_padded_with_duplicates(tmp_path):
    source = source_file(tmp_path)
    text = source.read_text(encoding="utf-8").replace(
        'return parameters["exit_bp"] < parameters["entry_bp"]', "return False"
    )
    source.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="exhausted at 0/2"):
        generate(source, tmp_path / "batch", count=2)
    manifest = json.loads((tmp_path / "batch" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "exhausted" and manifest["counts"]["rejected"] == 80


def test_declared_float_parameters_do_not_count_int_float_aliases_as_distinct(tmp_path):
    source = source_file(tmp_path, "cross_section")
    code = source.read_text(encoding="utf-8").replace(
        '"entry_percentile": [0.5, 0.6, 0.7, 0.8, 0.9]', '"entry_percentile": [0, 0.0, 0.5]'
    )
    source.write_text(code, encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate choices after"):
        BatchProgram(source)
