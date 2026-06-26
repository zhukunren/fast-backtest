"""Learn simple diagnostic rules for post-burst candidates.

This is a research helper only. It uses forward returns to discover which
current-bar features separate profitable candidates, then prints shallow tree
rules that can be translated into deterministic strategy conditions.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from tools.compare_post_burst_reclaim_paths import (  # noqa: E402
    DEFAULT_PANEL_PATH,
    _compact_date,
    _default_end_date,
    _load_panel_stock_codes,
    _read_window,
    _resolve_panel_path,
)
from tools.research_post_burst_variants import (  # noqa: E402
    _add_research_features,
    _base_setup,
    _build_cfg,
    _load_feature_panel,
)


def _split_csv(raw: object) -> tuple[str, ...]:
    return tuple(item for item in (str(part).strip() for part in str(raw or "").split(",")) if item)


FEATURES = [
    "ret_1",
    "ret_2",
    "ret_3",
    "ret_5",
    "ret_10",
    "ret_20",
    "ret_60",
    "prev_ret_1",
    "range_pct",
    "close_pos",
    "body_pct",
    "upper_shadow_pct",
    "lower_shadow_pct",
    "vol_ratio",
    "amount_ratio",
    "amount_ratio_5_20",
    "dev_ma5",
    "dev_ma10",
    "dev_ma20",
    "ma5_slope3",
    "ma10_slope5",
    "high_prox20",
    "high_prox60",
    "pullback20",
    "pullback60",
    "quiet_ratio",
    "seed_power",
    "flag_quality",
    "regime_score",
    "pbqr_score",
    "pbqr_rank",
    "burst_score",
    "burst_rank",
    "pos_ratio",
    "strong_ratio",
    "limit_ratio",
    "median_ret_5",
    "median_ret_20",
]


def _future_returns(panel: pd.DataFrame, horizons: tuple[int, ...]) -> pd.DataFrame:
    out = panel.copy()
    grouped = out.groupby("stock_code", sort=False)
    entry = grouped["open"].shift(-1)
    out["fwd_entry_open"] = entry
    for horizon in horizons:
        exit_close = grouped["close"].shift(-horizon)
        out[f"fwd_ret_{horizon}"] = exit_close / entry - 1.0
    fwd_cols = [f"fwd_ret_{h}" for h in horizons]
    out["fwd_best"] = out[fwd_cols].max(axis=1)
    out["fwd_worst"] = out[fwd_cols].min(axis=1)
    return out


def _candidate_frame(panel: pd.DataFrame) -> pd.DataFrame:
    quiet_params = {
        "pos_min": 0.42,
        "strong_min": 0.018,
        "strong_max": 0.22,
        "limit_max": 0.18,
        "median5_min": -0.06,
        "median20_min": -0.12,
        "ret1_min": -0.025,
        "ret1_max": 0.055,
        "range_max": 0.055,
        "close_pos_min": 0.55,
        "upper_max": 0.36,
        "vol_max": 1.45,
        "ma10_guard": 0.965,
        "ret20_min": 0.0,
        "ret20_max": 1.0,
        "amount_min": 3000.0,
    }
    burst_params = {
        "family": "burst",
        "pos_min": 0.42,
        "strong_min": 0.02,
        "strong_max": 0.24,
        "limit_max": 0.20,
        "median5_min": -0.06,
        "median20_min": -0.12,
        "burst_ret1_min": 0.085,
        "burst_ret1_max": 0.19,
        "burst_ret3_min": 0.10,
        "burst_ret5_min": 0.14,
        "burst_ret5_max": 0.78,
        "burst_prev_ret1_min": -0.04,
        "burst_close_pos_min": 0.70,
        "burst_body_min": 0.20,
        "burst_upper_max": 0.32,
        "burst_vol_min": 0.90,
        "burst_amount_min": 3000.0,
    }
    quiet = _base_setup(panel, quiet_params)
    burst = _base_setup(panel, burst_params)
    cand = panel.loc[(quiet | burst).fillna(False)].copy()
    cand["candidate_family"] = np.where(burst.loc[cand.index].to_numpy(dtype=bool), "burst", "quiet")
    return cand


def _print_group_stats(cand: pd.DataFrame) -> None:
    for group_col in ("candidate_family",):
        print(f"[STATS] by {group_col}")
        grouped = cand.groupby(group_col, sort=True)
        summary = grouped.agg(
            n=("stock_code", "size"),
            win3=("fwd_ret_3", lambda s: float((s > 0).mean())),
            avg3=("fwd_ret_3", "mean"),
            p75_3=("fwd_ret_3", lambda s: float(s.quantile(0.75))),
            win5=("fwd_ret_5", lambda s: float((s > 0).mean())),
            avg5=("fwd_ret_5", "mean"),
            p75_5=("fwd_ret_5", lambda s: float(s.quantile(0.75))),
        )
        print(summary.sort_values("avg5", ascending=False).to_string())


def _fit_tree(cand: pd.DataFrame, *, label_col: str, threshold: float, max_depth: int, min_leaf: int) -> None:
    from sklearn.tree import DecisionTreeClassifier, export_text
    from sklearn.metrics import roc_auc_score

    work = cand.dropna(subset=[label_col, *FEATURES]).copy()
    x = work.loc[:, FEATURES].astype(float)
    y = (work[label_col] >= threshold).astype(int)
    if len(work) < 100 or int(y.sum()) == 0 or int(y.sum()) == len(y):
        print(f"[TREE] skipped label={label_col} threshold={threshold}: rows={len(work)} positives={int(y.sum())}")
        return
    clf = DecisionTreeClassifier(max_depth=max_depth, min_samples_leaf=min_leaf, random_state=7)
    clf.fit(x, y)
    proba = clf.predict_proba(x)[:, 1]
    auc = roc_auc_score(y, proba)
    print(
        f"[TREE] label={label_col}>={threshold:.3f} rows={len(work)} pos_rate={float(y.mean()):.4f} "
        f"auc_in_sample={auc:.4f}"
    )
    importances = (
        pd.Series(clf.feature_importances_, index=FEATURES)
        .sort_values(ascending=False)
        .loc[lambda s: s > 0]
    )
    print("[IMPORTANCE]")
    print(importances.head(20).to_string())
    print("[RULES]")
    print(export_text(clf, feature_names=FEATURES, decimals=4, spacing=2))

    scored = work.copy()
    scored["_p"] = proba
    for cutoff in (0.50, 0.55, 0.60, 0.65, 0.70):
        keep = scored[scored["_p"] >= cutoff]
        if keep.empty:
            continue
        print(
            f"[CUTOFF] p>={cutoff:.2f} n={len(keep)} "
            f"win3={(keep['fwd_ret_3'] > 0).mean():.4f} avg3={keep['fwd_ret_3'].mean():.4f} "
            f"win5={(keep['fwd_ret_5'] > 0).mean():.4f} avg5={keep['fwd_ret_5'].mean():.4f} "
            f"avg_best={keep['fwd_best'].mean():.4f}"
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel-path", default=DEFAULT_PANEL_PATH)
    parser.add_argument("--start-date", default="20240102")
    parser.add_argument("--end-date", default="")
    parser.add_argument("--offset-days", type=int, default=250)
    parser.add_argument("--prefixes", default="300,301,688")
    parser.add_argument("--stock-limit", type=int, default=0)
    parser.add_argument("--max-depth", type=int, default=4)
    parser.add_argument("--min-leaf", type=int, default=35)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    panel_path = _resolve_panel_path(args.panel_path)
    start_date = _compact_date(args.start_date)
    end_date = _compact_date(args.end_date or _default_end_date(panel_path))
    args.prefixes = _split_csv(args.prefixes)
    stock_codes = _load_panel_stock_codes(panel_path, prefixes=args.prefixes, stock_limit=max(0, int(args.stock_limit)))
    cfg = _build_cfg(args, panel_path=panel_path, start_date=start_date, end_date=end_date)
    start_read, end_read = _read_window(start_date, end_date, offset_days=int(args.offset_days), cfg=cfg)
    print(f"[LEARN] stocks={len(stock_codes)} eval={start_date}-{end_date} read={start_read}-{end_read}")
    panel = _load_feature_panel(stock_codes, panel_path=panel_path, start_read=start_read, end_read=end_read, cfg=cfg)
    panel = _add_research_features(panel)
    panel = _future_returns(panel, horizons=(2, 3, 4, 5, 6))
    start_ts = pd.to_datetime(start_date, format="%Y%m%d").normalize()
    end_ts = pd.to_datetime(end_date, format="%Y%m%d").normalize()
    panel = panel[(panel["trade_date"] >= start_ts) & (panel["trade_date"] <= end_ts)].copy()
    cand = _candidate_frame(panel)
    print(f"[LEARN] panel_rows={len(panel)} candidate_rows={len(cand)}")
    _print_group_stats(cand)
    for label_col, threshold in (("fwd_ret_3", 0.0), ("fwd_ret_5", 0.0), ("fwd_best", 0.04)):
        _fit_tree(cand, label_col=label_col, threshold=threshold, max_depth=int(args.max_depth), min_leaf=int(args.min_leaf))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
