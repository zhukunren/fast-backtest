from __future__ import annotations

import configparser
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.loader_utils import pick_bool, pick_env_aliases, pick_float, pick_int, pick_raw, pick_text, split_csv_items
from config.parsing import parse_bool, parse_float, parse_int, pick_env, resolve_path


pytestmark = pytest.mark.unit


def _parser(data: dict[str, dict[str, str]]) -> configparser.ConfigParser:
    parser = configparser.ConfigParser()
    parser.read_dict(data)
    return parser


def test_parse_helpers_preserve_defaults_and_errors() -> None:
    assert parse_bool(None, True) is True
    assert parse_int(None, 7) == 7
    assert parse_float(None, 1.5) == 1.5
    assert parse_bool(" yes ", False) is True
    assert parse_int(" 12 ", 0) == 12
    assert parse_float(" 1.25 ", 0.0) == 1.25

    with pytest.raises(ValueError, match="无法解析为 bool"):
        parse_bool("maybe", False)
    with pytest.raises(ValueError, match="无法解析为 int: 空字符串"):
        parse_int(" ", 0)
    with pytest.raises(ValueError, match="无法解析为 float: 'abc'"):
        parse_float("abc", 0.0)


def test_pick_env_and_aliases_follow_expected_priority(monkeypatch) -> None:
    monkeypatch.delenv("PRIMARY_ENV", raising=False)
    monkeypatch.setenv("SECONDARY_ENV", "secondary")

    assert pick_env("PRIMARY_ENV", "fallback") == "fallback"
    assert pick_env_aliases("PRIMARY_ENV", "SECONDARY_ENV", fallback="fallback") == "secondary"

    monkeypatch.setenv("PRIMARY_ENV", "primary")
    assert pick_env("PRIMARY_ENV", "fallback") == "primary"
    assert pick_env_aliases("PRIMARY_ENV", "SECONDARY_ENV", fallback="fallback") == "primary"


def test_pick_text_and_split_csv_items_trim_values() -> None:
    parser = _parser({"demo": {"name": "  HELLO ", "empty": "   "}})

    assert pick_text(parser, "demo", "name", fallback="x", default="x", lower=True) == "hello"
    assert pick_text(parser, "demo", "empty", fallback="", default="fallback") == "fallback"
    assert split_csv_items(" 300, , 688 ,301 ,, ") == ("300", "688", "301")


def test_pick_raw_bool_int_float_cover_env_and_bounds(monkeypatch) -> None:
    parser = _parser({"demo": {"flag": "0", "count": "3", "ratio": "1.5"}})
    monkeypatch.setenv("DEMO_FLAG", "1")

    assert pick_raw(parser, "demo", "flag", env="DEMO_FLAG", fallback="0") == "1"
    assert pick_bool(parser, "demo", "flag", env="DEMO_FLAG", fallback="0", default=False) is True
    assert pick_int(parser, "demo", "count", fallback="0", default=0, minimum=5, maximum=7) == 5
    assert pick_float(parser, "demo", "ratio", fallback="0.0", default=0.0, minimum=0.0, maximum=1.0) == 1.0


def test_resolve_path_handles_blank_relative_and_absolute_values(tmp_path: Path) -> None:
    assert resolve_path(tmp_path, "   ") == tmp_path
    assert resolve_path(tmp_path, "nested/data") == (tmp_path / "nested/data").resolve()

    absolute = (tmp_path / "absolute-target").resolve()
    assert resolve_path(tmp_path, str(absolute)) == absolute
