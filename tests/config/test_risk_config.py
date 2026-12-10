import sys
from pathlib import Path
from types import SimpleNamespace

# Ensure repo root is on sys.path when running from tests/.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from strategies.spec import get_strategy_risk_config


def _make_module(meta):
    return SimpleNamespace(STRATEGY_META=meta)


def main():
    mod = _make_module(
        {
            "sort_spec": ["-score"],
            "portfolio_num_j": 1,
            "portfolio_num_i": 1,
            "risk_control": {
                "enable_nv": True,
                "enable_dd": False,
                "warn_dd": -0.05,
                "danger_dd": -0.08,
                "lock_dd": -0.12,
            },
        }
    )
    cfg = get_strategy_risk_config(module=mod)
    assert cfg.enable_nv is True
    assert cfg.enable_dd is False
    assert abs(cfg.warn_dd + 0.05) < 1e-9

    mod2 = _make_module({"sort_spec": ["-score"], "portfolio_num_j": 1, "portfolio_num_i": 1})
    cfg2 = get_strategy_risk_config(module=mod2)
    assert cfg2.enable_nv is False
    assert cfg2.enable_dd is False

    print("[OK] risk config parsing")


if __name__ == "__main__":
    main()
