from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.output_utils import clear_output_files


def _make_cfg(tmp_path: Path):
    return SimpleNamespace(
        paths=SimpleNamespace(
            signal_data=tmp_path / "signal_data",
            stock_data=tmp_path / "stock_data",
            trade_data=tmp_path / "trade_data",
            return_date=tmp_path / "return_date",
            return_date_with_returns=tmp_path / "return_date_with_returns",
            net_value_unique_date=tmp_path / "net_value_unique_date",
        )
    )


def test_clear_output_files_accepts_none_output_sink(tmp_path: Path) -> None:
    cfg = _make_cfg(tmp_path)
    targets = [
        cfg.paths.signal_data,
        cfg.paths.stock_data,
        cfg.paths.trade_data,
        cfg.paths.return_date,
        cfg.paths.return_date_with_returns,
        cfg.paths.net_value_unique_date,
    ]
    for folder in targets:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "keep.txt").write_text("keep", encoding="utf-8")
        (folder / "sample.csv").write_text("a,b\n1,2\n", encoding="utf-8")

    clear_output_files(cfg, output_sink=None, printer=lambda *_args, **_kwargs: None)

    for folder in targets:
        assert (folder / "keep.txt").exists()
        assert not (folder / "sample.csv").exists()
