from __future__ import annotations

from strategy_lab.checks import check_program, source_checks
from strategy_lab.cli import scaffold


def test_templates_compile_and_checks_reject_direct_lookahead(tmp_path):
    source = tmp_path / "source.py"
    scaffold("cross_section", source)
    assert check_program(source, samples=3)["ok"]
    source.write_text("def feature(df):\n    return df.close.shift(-1)\n", encoding="utf-8")
    assert source_checks(source)[0]["code"] == "future_period"
    source.write_text("def feature(df):\n    return df.close.rolling(20, center=True).mean()\n", encoding="utf-8")
    assert source_checks(source)[0]["code"] == "centered_window"
    source.write_text("import os\nos.remove('outside')\n", encoding="utf-8")
    issue = source_checks(source)[0]
    assert issue["code"] == "framework_source_policy"
    assert "strategy_unsafe_import" in issue["message"]
