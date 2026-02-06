from __future__ import annotations

from pathlib import Path
import re
import random

ROOT = Path.cwd()
TEMPLATE_PATH = ROOT / "strategies" / "templates" / "template.py"
OUT_DIR = ROOT / "strategies" / "generated"

text = TEMPLATE_PATH.read_text(encoding="utf-8")


def replace_block(src: str, block_id: str, new_lines: list[str]) -> str:
    pattern = rf"(^[ \t]*#\s*<editable id=\"{block_id}\">[^\n]*\n)(.*?)(^[ \t]*#\s*</editable>[^\n]*\n)"
    m = re.search(pattern, src, flags=re.S | re.M)
    if not m:
        raise ValueError(f"block not found: {block_id}")
    indent_match = re.match(r"^([ \t]*)#", m.group(1))
    indent = indent_match.group(1) if indent_match else ""
    new_content = "".join(indent + line + "\n" for line in new_lines)
    return src[: m.start(2)] + new_content + src[m.end(2) :]


INDEX_CODES = [
    "000300.SH",
    "000001.SH",
    "399001.SZ",
    "000016.SH",
    "000905.SH",
]


def timing_ma_cross(rng: random.Random) -> list[str]:
    s = rng.choice([5, 8, 10, 12])
    l = rng.choice([30, 40, 60, 90])
    if l <= s:
        l = s + 20
    return [
        f"# timing: MA cross ({s}/{l})",
        "index_df[\"close\"] = pd.to_numeric(index_df[\"close\"], errors=\"raise\")",
        f"index_df[\"ma_s\"] = index_df[\"close\"].rolling({s}, min_periods={s}).mean()",
        f"index_df[\"ma_l\"] = index_df[\"close\"].rolling({l}, min_periods={l}).mean()",
        "idx_signal = index_df[\"ma_s\"] > index_df[\"ma_l\"]",
        "index_df[\"time_ok\"] = idx_signal.fillna(False).astype(bool)",
    ]


def timing_ema_cross(rng: random.Random) -> list[str]:
    s = rng.choice([5, 8, 10, 12])
    l = rng.choice([20, 30, 40, 60])
    if l <= s:
        l = s + 15
    return [
        f"# timing: EMA cross ({s}/{l})",
        "index_df[\"close\"] = pd.to_numeric(index_df[\"close\"], errors=\"raise\")",
        f"index_df[\"ema_s\"] = index_df[\"close\"].ewm(span={s}, adjust=False).mean()",
        f"index_df[\"ema_l\"] = index_df[\"close\"].ewm(span={l}, adjust=False).mean()",
        "idx_signal = index_df[\"ema_s\"] > index_df[\"ema_l\"]",
        "index_df[\"time_ok\"] = idx_signal.fillna(False).astype(bool)",
    ]


def timing_rsi(rng: random.Random) -> list[str]:
    n = rng.choice([6, 9, 12, 14])
    thr = rng.choice([50, 55, 60])
    return [
        f"# timing: RSI>{thr} ({n})",
        "index_df[\"close\"] = pd.to_numeric(index_df[\"close\"], errors=\"raise\")",
        "delta = index_df[\"close\"].diff()",
        "up = delta.clip(lower=0)",
        "down = -delta.clip(upper=0)",
        f"roll_up = up.rolling({n}, min_periods={n}).mean()",
        f"roll_down = down.rolling({n}, min_periods={n}).mean()",
        "roll_down = roll_down.replace(0, np.nan)",
        "rs = roll_up / roll_down",
        "rsi = 100 - 100 / (1 + rs)",
        f"index_df[\"time_ok\"] = (rsi > {thr}).fillna(False).astype(bool)",
    ]


def timing_price_above_ma(rng: random.Random) -> list[str]:
    n = rng.choice([20, 30, 50, 60])
    return [
        f"# timing: close>MA & MA rising ({n})",
        "index_df[\"close\"] = pd.to_numeric(index_df[\"close\"], errors=\"raise\")",
        f"index_df[\"ma\"] = index_df[\"close\"].rolling({n}, min_periods={n}).mean()",
        "ma_up = index_df[\"ma\"].diff() > 0",
        "idx_signal = (index_df[\"close\"] > index_df[\"ma\"]) & ma_up",
        "index_df[\"time_ok\"] = idx_signal.fillna(False).astype(bool)",
    ]


def timing_momentum(rng: random.Random) -> list[str]:
    s = rng.choice([5, 10, 15])
    l = rng.choice([20, 30, 40, 60])
    if l <= s:
        l = s + 20
    return [
        f"# timing: momentum ({s}/{l})",
        "index_df[\"close\"] = pd.to_numeric(index_df[\"close\"], errors=\"raise\")",
        f"ret_s = index_df[\"close\"].pct_change({s})",
        f"ret_l = index_df[\"close\"].pct_change({l})",
        "idx_signal = (ret_s > 0) & (ret_l > 0)",
        "index_df[\"time_ok\"] = idx_signal.fillna(False).astype(bool)",
    ]


def timing_breakout(rng: random.Random) -> list[str]:
    n = rng.choice([20, 30, 40, 55])
    return [
        f"# timing: breakout ({n})",
        "index_df[\"close\"] = pd.to_numeric(index_df[\"close\"], errors=\"raise\")",
        f"roll_high = index_df[\"close\"].rolling({n}, min_periods={n}).max()",
        "idx_signal = index_df[\"close\"] > roll_high.shift(1)",
        "index_df[\"time_ok\"] = idx_signal.fillna(False).astype(bool)",
    ]


def timing_volatility(rng: random.Random) -> list[str]:
    n = rng.choice([10, 15, 20, 30])
    thr = rng.choice([0.01, 0.015, 0.02, 0.025])
    return [
        f"# timing: low vol ({n})",
        "index_df[\"close\"] = pd.to_numeric(index_df[\"close\"], errors=\"raise\")",
        "ret = index_df[\"close\"].pct_change(1)",
        f"vol = ret.rolling({n}, min_periods={n}).std()",
        f"index_df[\"time_ok\"] = (vol < {thr}).fillna(False).astype(bool)",
    ]


def timing_ma_slope(rng: random.Random) -> list[str]:
    n = rng.choice([20, 30, 50])
    return [
        f"# timing: MA slope ({n})",
        "index_df[\"close\"] = pd.to_numeric(index_df[\"close\"], errors=\"raise\")",
        f"ma = index_df[\"close\"].rolling({n}, min_periods={n}).mean()",
        "idx_signal = ma.diff() > 0",
        "index_df[\"time_ok\"] = idx_signal.fillna(False).astype(bool)",
    ]


TIMING_VARIANTS = [
    timing_ma_cross,
    timing_ema_cross,
    timing_rsi,
    timing_price_above_ma,
    timing_momentum,
    timing_breakout,
    timing_volatility,
    timing_ma_slope,
]


def style_1_params(rng: random.Random):
    fast = rng.choice([5, 7, 9, 12, 15, 18])
    slow = rng.choice([30, 40, 50, 60, 80, 100])
    if slow <= fast:
        slow = fast + 25
    mom_n = rng.choice([5, 10, 15, 20, 30, 40])
    vol_n = rng.choice([10, 20, 30, 40])
    w1 = rng.choice([0.8, 1.0, 1.2])
    w2 = rng.choice([1.0, 1.5, 2.0])
    w3 = rng.choice([0.3, 0.5, 0.7])
    w4 = rng.choice([0.1, 0.2, 0.3])
    mom_thr = rng.choice([0.02, 0.03, 0.05])
    mom_thr2 = rng.choice([0.01, 0.02, 0.03])
    vol_thr = rng.choice([1.0, 1.1, 1.2, 1.3, 1.5])
    return (fast, slow, mom_n, vol_n, w1, w2, w3, w4, mom_thr, mom_thr2, vol_thr)


def style_1_lines(params, sid):
    fast, slow, mom_n, vol_n, w1, w2, w3, w4, mom_thr, mom_thr2, vol_thr = params
    ind = [
        f"# ====== Style 01: Trend/Momentum/Volume (id={sid}) ======",
        f"df[\"ma_fast\"] = df[\"close\"].rolling({fast}, min_periods={fast}).mean()",
        f"df[\"ma_slow\"] = df[\"close\"].rolling({slow}, min_periods={slow}).mean()",
        f"df[\"mom_n\"] = df[\"close\"].pct_change({mom_n})",
        "df[\"ret_1\"] = df[\"close\"].pct_change(1)",
        f"df[\"vol_ma\"] = df[\"volume\"].rolling({vol_n}, min_periods={vol_n}).mean()",
        "df[\"vol_ratio\"] = df[\"volume\"] / df[\"vol_ma\"]",
        "df[\"ma_slope\"] = df[\"ma_fast\"].diff()",
        "df[\"vol_ratio\"] = df[\"vol_ratio\"].replace([np.inf, -np.inf], np.nan)",
    ]
    feat = [
        "# ====== TopN Score ======",
        "trend = (df[\"ma_fast\"] / df[\"ma_slow\"] - 1.0)",
        "mom = df[\"mom_n\"].clip(lower=-0.5, upper=0.8)",
        "vol_boost = (df[\"vol_ratio\"] - 1.0).clip(lower=-0.5, upper=2.0)",
        f"score_raw = {w1} * trend + {w2} * mom + {w3} * vol_boost + {w4} * df[\"ma_slope\"]",
        "df[\"score\"] = score_raw.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)",
    ]
    cond = [
        "# ====== Conditions ======",
        "trend_up = df[\"ma_fast\"] > df[\"ma_slow\"]",
        f"mom_ok = df[\"mom_n\"] > {mom_thr}",
        f"vol_ok = df[\"vol_ratio\"] > {vol_thr}",
        "buy_cond = trend_up & mom_ok & vol_ok",
        f"sell_cond = (~trend_up) | (df[\"mom_n\"] < -{mom_thr2})",
        "buy_cond = buy_cond.fillna(False)",
        "sell_cond = sell_cond.fillna(False)",
    ]
    return ind, feat, cond


def style_2_params(rng: random.Random):
    fast = rng.choice([5, 8, 10, 12])
    slow = rng.choice([20, 26, 30, 40, 50])
    if slow <= fast:
        slow = fast + 15
    signal = rng.choice([6, 9, 12])
    ret_n = rng.choice([5, 10, 20])
    vol_n = rng.choice([10, 20, 30])
    w1 = rng.choice([0.5, 0.8, 1.0])
    w2 = rng.choice([0.5, 0.8, 1.2])
    return (fast, slow, signal, ret_n, vol_n, w1, w2)


def style_2_lines(params, sid):
    fast, slow, signal, ret_n, vol_n, w1, w2 = params
    ind = [
        f"# ====== Style 02: EMA + MACD (id={sid}) ======",
        f"df[\"ema_fast\"] = df[\"close\"].ewm(span={fast}, adjust=False).mean()",
        f"df[\"ema_slow\"] = df[\"close\"].ewm(span={slow}, adjust=False).mean()",
        "df[\"macd\"] = df[\"ema_fast\"] - df[\"ema_slow\"]",
        f"df[\"macd_signal\"] = df[\"macd\"].ewm(span={signal}, adjust=False).mean()",
        "df[\"macd_hist\"] = df[\"macd\"] - df[\"macd_signal\"]",
        f"df[\"ret_n\"] = df[\"close\"].pct_change({ret_n})",
        f"df[\"vol_n\"] = df[\"ret_n\"].rolling({vol_n}, min_periods={vol_n}).std()",
    ]
    feat = [
        "# ====== TopN Score ======",
        f"score_raw = df[\"macd_hist\"] + {w1} * df[\"ret_n\"] - {w2} * df[\"vol_n\"]",
        "df[\"score\"] = score_raw.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)",
    ]
    cond = [
        "# ====== Conditions ======",
        "trend = df[\"ema_fast\"] > df[\"ema_slow\"]",
        "buy_cond = trend & (df[\"macd_hist\"] > 0) & (df[\"ret_n\"] > 0)",
        "sell_cond = (~trend) | (df[\"macd_hist\"] < 0)",
        "buy_cond = buy_cond.fillna(False)",
        "sell_cond = sell_cond.fillna(False)",
    ]
    return ind, feat, cond


def style_3_params(rng: random.Random):
    rsi_n = rng.choice([6, 9, 12, 14, 18])
    bb_n = rng.choice([15, 20, 25, 30])
    bb_k = rng.choice([1.5, 2.0, 2.5])
    rsi_buy = rng.choice([25, 30, 35])
    rsi_sell = rng.choice([55, 60, 65])
    return (rsi_n, bb_n, bb_k, rsi_buy, rsi_sell)


def style_3_lines(params, sid):
    rsi_n, bb_n, bb_k, rsi_buy, rsi_sell = params
    ind = [
        f"# ====== Style 03: RSI + Bollinger (id={sid}) ======",
        "delta = df[\"close\"].diff()",
        "up = delta.clip(lower=0)",
        "down = -delta.clip(upper=0)",
        f"roll_up = up.rolling({rsi_n}, min_periods={rsi_n}).mean()",
        f"roll_down = down.rolling({rsi_n}, min_periods={rsi_n}).mean()",
        "roll_down = roll_down.replace(0, np.nan)",
        "rs = roll_up / roll_down",
        "df[\"rsi\"] = 100 - 100 / (1 + rs)",
        f"df[\"bb_mid\"] = df[\"close\"].rolling({bb_n}, min_periods={bb_n}).mean()",
        f"df[\"bb_std\"] = df[\"close\"].rolling({bb_n}, min_periods={bb_n}).std()",
        "df[\"bb_std\"] = df[\"bb_std\"].replace(0, np.nan)",
        f"df[\"bb_upper\"] = df[\"bb_mid\"] + {bb_k} * df[\"bb_std\"]",
        f"df[\"bb_lower\"] = df[\"bb_mid\"] - {bb_k} * df[\"bb_std\"]",
        "df[\"bb_pos\"] = (df[\"close\"] - df[\"bb_mid\"]) / df[\"bb_std\"]",
    ]
    feat = [
        "# ====== TopN Score ======",
        "score_raw = (-df[\"bb_pos\"].abs()) + (50 - df[\"rsi\"]) / 50.0",
        "df[\"score\"] = score_raw.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)",
    ]
    cond = [
        "# ====== Conditions ======",
        f"buy_cond = (df[\"close\"] < df[\"bb_lower\"]) & (df[\"rsi\"] < {rsi_buy})",
        f"sell_cond = (df[\"close\"] > df[\"bb_mid\"]) | (df[\"rsi\"] > {rsi_sell})",
        "buy_cond = buy_cond.fillna(False)",
        "sell_cond = sell_cond.fillna(False)",
    ]
    return ind, feat, cond


def style_4_params(rng: random.Random):
    n = rng.choice([20, 30, 40, 55])
    vol_n = rng.choice([10, 20, 30])
    vol_thr = rng.choice([1.1, 1.2, 1.3, 1.5])
    w = rng.choice([0.3, 0.5, 0.8])
    return (n, vol_n, vol_thr, w)


def style_4_lines(params, sid):
    n, vol_n, vol_thr, w = params
    ind = [
        f"# ====== Style 04: Donchian Breakout (id={sid}) ======",
        f"df[\"donchian_high\"] = df[\"high\"].rolling({n}, min_periods={n}).max()",
        f"df[\"donchian_low\"] = df[\"low\"].rolling({n}, min_periods={n}).min()",
        f"df[\"vol_ma\"] = df[\"volume\"].rolling({vol_n}, min_periods={vol_n}).mean()",
        "df[\"vol_ratio\"] = df[\"volume\"] / df[\"vol_ma\"]",
        "df[\"vol_ratio\"] = df[\"vol_ratio\"].replace([np.inf, -np.inf], np.nan)",
    ]
    feat = [
        "# ====== TopN Score ======",
        "prev_high = df[\"donchian_high\"].shift(1)",
        f"score_raw = (df[\"close\"] / prev_high - 1.0) + {w} * (df[\"vol_ratio\"] - 1.0)",
        "df[\"score\"] = score_raw.replace([np.inf, -np.inf], np.nan).fillna(-1e9).astype(float)",
    ]
    cond = [
        "# ====== Conditions ======",
        "prev_high = df[\"donchian_high\"].shift(1)",
        f"buy_cond = (df[\"close\"] > prev_high) & (df[\"vol_ratio\"] > {vol_thr})",
        "sell_cond = df[\"close\"] < df[\"donchian_low\"].shift(1)",
        "buy_cond = buy_cond.fillna(False)",
        "sell_cond = sell_cond.fillna(False)",
    ]
    return ind, feat, cond

