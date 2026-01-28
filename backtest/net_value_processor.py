"""
净值处理模块 - 组合净值计算
"""
from __future__ import annotations

import os
from typing import Dict, Optional

import numpy as np
import pandas as pd

from config import get_config
from core.execution_policy import get_execution_policy
from core import get_store, MemoryStore
from .risk_control import apply_risk_control

try:
    from numba import njit
    _NUMBA_AVAILABLE = True
except Exception:
    njit = None
    _NUMBA_AVAILABLE = False

_NET_VALUE_JIT_WARNED = False


def _get_risk_ratios(cfg):
    return (
        cfg.run.risk_nv_ratio_normal,
        cfg.run.risk_nv_ratio_warning,
        cfg.run.risk_nv_ratio_danger,
        cfg.run.risk_nv_ratio_clear,
    ), (
        cfg.run.risk_dd_ratio_normal,
        cfg.run.risk_dd_ratio_warning,
        cfg.run.risk_dd_ratio_danger,
        cfg.run.risk_dd_ratio_lock,
    )


def _summarize_risk_control(name: str, df: pd.DataFrame) -> dict:
    out = {"portfolio": name}
    if "risk_state" in df.columns:
        state_counts = df["risk_state"].value_counts(dropna=False).to_dict()
        for key, val in state_counts.items():
            out[f"risk_state_{key}"] = int(val)
    if "dd_state" in df.columns:
        dd_counts = df["dd_state"].value_counts(dropna=False).to_dict()
        for key, val in dd_counts.items():
            out[f"dd_state_{key}"] = int(val)
    if "drawdown" in df.columns:
        out["max_drawdown"] = float(pd.to_numeric(df["drawdown"], errors="coerce").min())
    if "utilization_rate" in df.columns:
        out["avg_utilization"] = float(pd.to_numeric(df["utilization_rate"], errors="coerce").mean())
    return out


def _write_risk_summary(
    processed: dict[str, pd.DataFrame],
    *,
    store: MemoryStore | None = None,
    output_folder: str | None = None,
) -> None:
    if not processed:
        return
    rows = []
    for name, df in processed.items():
        if df is None or df.empty:
            continue
        rows.append(_summarize_risk_control(name, df))
    if not rows:
        return
    summary_df = pd.DataFrame(rows)
    store = store or get_store()
    cfg = get_config()
    if bool(cfg.run.fast_pipeline):
        store.risk_control_summary_df = summary_df.copy()
        print(f"[RISK_SUMMARY] stored=memory rows={len(summary_df)}")
        return
    out_dir = output_folder or str(cfg.paths.net_value_unique_date)
    os.makedirs(out_dir, exist_ok=True)
    output_path = os.path.join(out_dir, "risk_control_summary.csv")
    summary_df.to_csv(output_path, index=False)
    print(f"[RISK_SUMMARY] stored={output_path} rows={len(summary_df)}")


def add_position_and_returns(df: pd.DataFrame) -> pd.DataFrame:
    """
    计算日收益率，买入信号第二天开盘买，卖出信号第二天开盘卖
    """
    df = df.copy()
    if "trade_date" in df.columns:
        df["trade_date"] = pd.to_datetime(df["trade_date"], errors="raise").dt.normalize()
        if df["trade_date"].isna().any():
            bad = df.loc[df["trade_date"].isna()].head(5).to_dict(orient="records")
            raise ValueError(f"trade_date 存在 NaT（示例：{bad}）")
        df = df.sort_values("trade_date").reset_index(drop=True)
    else:
        df = df.reset_index(drop=True)
    n = len(df)

    positions = [0] * n
    is_exit_day = [False] * n
    holding = False

    for i in range(n):
        if i > 0:
            sig = df.loc[i - 1, "direction"]
            if sig == "buy":
                holding = True
            elif sig == "sell":
                if holding:
                    is_exit_day[i] = True
                holding = False
        positions[i] = int(holding)

    daily_returns = [0.0] * n
    for i in range(n):
        prev_h = positions[i - 1] if i > 0 else 0
        curr_h = positions[i]

        if curr_h == 1 and prev_h == 0:
            open_i = df.loc[i, "open"]
            close_i = df.loc[i, "close"]
            daily_returns[i] = close_i / open_i - 1 if open_i else 0.0
        elif curr_h == 1 and prev_h == 1:
            close_i = df.loc[i, "close"]
            close_prev = df.loc[i - 1, "close"]
            daily_returns[i] = close_i / close_prev - 1 if close_prev else 0.0
        elif is_exit_day[i]:
            open_i = df.loc[i, "open"]
            close_prev = df.loc[i - 1, "close"]
            daily_returns[i] = open_i / close_prev - 1 if close_prev else 0.0
        else:
            daily_returns[i] = 0.0

    df["position"] = positions
    df["daily_return"] = daily_returns
    df["net_value"] = (1 + pd.Series(daily_returns)).cumprod()

    return df


if _NUMBA_AVAILABLE:

    @njit(cache=True)
    def _calc_position_returns_close_jit(open_arr, close_arr, entry_arr, exit_arr):
        n = len(open_arr)
        positions = np.zeros(n, dtype=np.int8)
        buy_price = np.empty(n, dtype=np.float64)
        sell_price = np.empty(n, dtype=np.float64)
        daily_return = np.zeros(n, dtype=np.float64)
        trade_return = np.empty(n, dtype=np.float64)
        net_value = np.empty(n, dtype=np.float64)

        buy_price.fill(np.nan)
        sell_price.fill(np.nan)
        trade_return.fill(np.nan)

        prev_pos = 0
        last_entry = np.nan
        net = 1.0

        for i in range(n):
            e = entry_arr[i]
            x = exit_arr[i]

            curr = prev_pos
            if prev_pos == 0 and e:
                curr = 0 if x else 1
            elif prev_pos == 1 and x:
                curr = 0

            positions[i] = curr

            buy_exec = (prev_pos == 0) and e
            sell_exec = ((prev_pos == 1) and x) or ((prev_pos == 0) and e and x)

            if buy_exec:
                buy_price[i] = open_arr[i]
                last_entry = open_arr[i]
            if sell_exec:
                sell_price[i] = close_arr[i]

            dr = 0.0
            if buy_exec:
                o = open_arr[i]
                if o != 0:
                    dr = close_arr[i] / o - 1.0
            elif prev_pos == 1:
                if i > 0:
                    c_prev = close_arr[i - 1]
                    if c_prev != 0:
                        dr = close_arr[i] / c_prev - 1.0

            daily_return[i] = dr
            net = net * (1.0 + dr)
            net_value[i] = net

            if sell_exec:
                if (not np.isnan(last_entry)) and last_entry != 0:
                    trade_return[i] = sell_price[i] / last_entry - 1.0
                else:
                    trade_return[i] = 0.0

            prev_pos = curr

        return positions, buy_price, sell_price, daily_return, trade_return, net_value

else:

    def _calc_position_returns_close_jit(open_arr, close_arr, entry_arr, exit_arr):
        raise RuntimeError("numba not available")


def add_position_and_returns_close_jit(df: pd.DataFrame) -> pd.DataFrame:
    """
    add_position_and_returns_close 的 numba 版本（需要 numba）。
    """
    if not _NUMBA_AVAILABLE:
        raise RuntimeError("numba not available")

    df = df.copy()
    if "trade_date" in df.columns:
        df["trade_date"] = pd.to_datetime(df["trade_date"], errors="raise").dt.normalize()
        if df["trade_date"].isna().any():
            bad = df.loc[df["trade_date"].isna()].head(5).to_dict(orient="records")
            raise ValueError(f"trade_date 存在 NaT（示例：{bad}）")
        df = df.sort_values("trade_date").reset_index(drop=True)
    else:
        df = df.reset_index(drop=True)

    n = len(df)
    direction = df["direction"].to_numpy()
    entry = np.zeros(n, dtype=np.bool_)
    exit_ = np.zeros(n, dtype=np.bool_)

    for i in range(n):
        exit_[i] = direction[i] == "sell"
        if i > 0:
            entry[i] = direction[i - 1] == "buy"

    open_arr = pd.to_numeric(df["open"], errors="raise").to_numpy(dtype="float64", copy=False)
    close_arr = pd.to_numeric(df["close"], errors="raise").to_numpy(dtype="float64", copy=False)

    positions, buy_price, sell_price, daily_return, trade_return, net_value = _calc_position_returns_close_jit(
        open_arr, close_arr, entry, exit_
    )

    df["position"] = positions
    df["buy_price"] = buy_price
    df["sell_price"] = sell_price
    df["daily_return"] = daily_return
    df["net_value"] = net_value
    df["trade_return"] = trade_return

    fmt_pct = lambda x: f"{x * 100:.2f}%" if pd.notna(x) else np.nan
    df["daily_return_pct"] = df["daily_return"].apply(fmt_pct)
    df["trade_return_pct"] = df["trade_return"].apply(fmt_pct)
    return df


def add_position_and_returns_close_auto(df: pd.DataFrame) -> pd.DataFrame:
    """
    根据配置选择 numba / 纯 Python 版本。
    """
    global _NET_VALUE_JIT_WARNED
    cfg = get_config()
    use_jit = bool(cfg.performance.net_value_jit)
    policy = get_execution_policy(cfg)

    if policy.sell_timing == "next_open":
        return add_position_and_returns(df)

    if use_jit and _NUMBA_AVAILABLE:
        try:
            return add_position_and_returns_close_jit(df)
        except Exception as e:
            if not _NET_VALUE_JIT_WARNED:
                print(f"add_position_and_returns_close_jit 失败，已回退到纯 Python：{e}")
                _NET_VALUE_JIT_WARNED = True
    elif use_jit and (not _NUMBA_AVAILABLE):
        if not _NET_VALUE_JIT_WARNED:
            print("NET_VALUE_JIT=1 但未安装 numba，已回退到纯 Python。")
            _NET_VALUE_JIT_WARNED = True

    return add_position_and_returns_close(df)


def add_position_and_returns_close(df: pd.DataFrame) -> pd.DataFrame:
    """
    计算日收益率：
    - 买入信号第二天开盘买
    - 卖出信号当日收盘卖
    """
    df = df.copy()
    if "trade_date" in df.columns:
        df["trade_date"] = pd.to_datetime(df["trade_date"], errors="raise").dt.normalize()
        if df["trade_date"].isna().any():
            bad = df.loc[df["trade_date"].isna()].head(5).to_dict(orient="records")
            raise ValueError(f"trade_date 存在 NaT（示例：{bad}）")
        df = df.sort_values("trade_date").reset_index(drop=True)
    else:
        df = df.reset_index(drop=True)
    n = len(df)

    df["entry"] = (df["direction"].shift(1) == "buy")
    df["exit"] = (df["direction"] == "sell")

    entry = df["entry"].fillna(False).astype(bool)
    exit_ = df["exit"].fillna(False).astype(bool)

    positions = []
    prev = 0
    for e, x in zip(entry.to_numpy(dtype=bool), exit_.to_numpy(dtype=bool)):
        if prev == 0 and e:
            curr = 0 if x else 1
        elif prev == 1 and x:
            curr = 0
        else:
            curr = prev
        positions.append(curr)
        prev = curr
    df["position"] = pd.Series(positions, index=df.index, dtype=int)
    prev_pos = df["position"].shift(1).fillna(0).astype(int)

    buy_exec = (prev_pos == 0) & (df["entry"])
    sell_exec = ((prev_pos == 1) & (df["exit"])) | ((prev_pos == 0) & df["entry"] & df["exit"])

    df["buy_price"] = df["open"].where(buy_exec, np.nan)
    df["sell_price"] = df["close"].where(sell_exec, np.nan)

    daily_return = pd.Series(0.0, index=df.index)
    open_price = df["open"]
    close_price = df["close"]
    prev_close = df["close"].shift(1)

    mask_intraday = (prev_pos == 0) & df["entry"] & df["exit"]
    mask_open_only = (prev_pos == 0) & df["entry"] & (~df["exit"])
    mask_hold = (prev_pos == 1) & (~df["exit"])
    mask_close = (prev_pos == 1) & df["exit"]

    oc_return = (close_price / open_price - 1).where(open_price != 0, 0.0)
    daily_return.loc[mask_open_only] = oc_return.loc[mask_open_only]
    daily_return.loc[mask_intraday] = oc_return.loc[mask_intraday]

    cc_return = (close_price / prev_close - 1).where(prev_close != 0, 0.0)
    hold_or_close = mask_hold | mask_close
    daily_return.loc[hold_or_close] = cc_return.loc[hold_or_close]

    df["daily_return"] = daily_return
    df["net_value"] = (1 + df["daily_return"]).cumprod()

    entry_price = df["open"].where(buy_exec, np.nan)
    entry_price_ffill = entry_price.ffill()

    trade_return = pd.Series(np.nan, index=df.index, dtype="float64")
    valid_entry = entry_price_ffill.notna() & (entry_price_ffill != 0)
    mask_sell_valid = sell_exec & valid_entry
    trade_return.loc[mask_sell_valid] = df.loc[mask_sell_valid, "sell_price"] / entry_price_ffill.loc[mask_sell_valid] - 1
    trade_return.loc[sell_exec & (~valid_entry)] = 0.0
    df["trade_return"] = trade_return

    fmt_pct = lambda x: f"{x * 100:.2f}%" if pd.notna(x) else np.nan
    df["daily_return_pct"] = df["daily_return"].apply(fmt_pct)
    df["trade_return_pct"] = df["trade_return"].apply(fmt_pct)

    df.drop(columns=["entry", "exit"], inplace=True)
    return df


def merge_net_value_by_trade_date(*, store: MemoryStore | None = None) -> pd.DataFrame:
    cfg = get_config()
    store = store or get_store()
    fast_pipeline = bool(cfg.run.fast_pipeline)
    input_folder = str(cfg.paths.return_date_with_returns)
    output_folder = str(cfg.paths.net_value_unique_date)
    if not fast_pipeline:
        os.makedirs(output_folder, exist_ok=True)

    dfs = []

    if fast_pipeline:
        items = [
            (name, store.return_date_with_returns_dict.get(name))
            for name in sorted(store.return_date_with_returns_dict.keys(), key=str.casefold)
        ]
        if not items:
            raise FileNotFoundError("fast_pipeline=1 但 return_date_with_returns_dict 为空。")
    else:
        items = []
        for file in sorted(os.listdir(input_folder), key=str.casefold):
            if not file.lower().endswith((".csv", ".xls", ".xlsx")):
                continue
            input_path = os.path.join(input_folder, file)
            filename, _ = os.path.splitext(file)
            items.append((filename, input_path))

        if not items:
            raise FileNotFoundError(f"return_date_with_returns 下未找到任何净值文件：{input_folder}")

    for name, source in items:
        if fast_pipeline:
            df = source
        else:
            input_path = source
            ext = os.path.splitext(input_path)[1].lower()
            if ext == ".csv":
                df = pd.read_csv(input_path)
            else:
                df = pd.read_excel(input_path)

        if df is None or df.empty:
            raise ValueError(f"净值数据为空：{name}")

        missing_cols = {"trade_date", "net_value"} - set(df.columns)
        if missing_cols:
            raise KeyError(f"净值数据缺少列 {sorted(missing_cols)}：{name}")

        df = df.loc[:, ["trade_date", "net_value"]].copy()
        df["trade_date"] = pd.to_datetime(df["trade_date"], errors="raise").dt.normalize()
        if df["trade_date"].isna().any():
            raise ValueError(f"净值数据存在无法解析的 trade_date：{name}")

        df["net_value"] = pd.to_numeric(df["net_value"], errors="raise")
        if df["net_value"].isna().any():
            raise ValueError(f"净值数据存在无法解析的 net_value：{name}")

        df = df.sort_values("trade_date", kind="mergesort").drop_duplicates(subset=["trade_date"], keep="last")
        df = df.set_index("trade_date")
        df = df.rename(columns={"net_value": f"{name}_net_value"})
        dfs.append(df)

    merged_df = pd.concat(dfs, axis=1, sort=True)
    merged_df = merged_df.sort_index()

    value_cols = list(merged_df.columns)
    merged_df[value_cols] = merged_df[value_cols].apply(pd.to_numeric, errors="raise")
    merged_df[value_cols] = merged_df[value_cols].ffill()
    merged_df["sum_net_value"] = merged_df[value_cols].mean(axis=1, skipna=True)

    out = merged_df.reset_index().rename(columns={"index": "trade_date"})
    store.merged_net_value_df = out.copy()

    if fast_pipeline:
        print("已完成净值合并（fast_pipeline=1：输出写入内存 merged_net_value_df）")
        return out

    output_path = os.path.join(output_folder, "merged_net_value_with_sum.csv")
    out.to_csv(output_path, index=False)
    print(f"已成功保存合并文件到: {output_path}")
    return out


def merge_net_value_from_trading_dfs(
    trading_dfs: Dict[str, pd.DataFrame],
    *,
    output_folder: Optional[str] = None,
    write_file: bool = True,
    store: MemoryStore | None = None,
) -> pd.DataFrame:
    if not trading_dfs:
        raise ValueError("trading_dfs 为空，无法合并净值。")

    cfg = get_config()
    fast_pipeline = bool(cfg.run.fast_pipeline)
    store = store or get_store()
    nv_ratios, dd_ratios = _get_risk_ratios(cfg)

    processed = {}
    for name, df in trading_dfs.items():
        if df is None or df.empty:
            raise ValueError(f"{name}: trading_df 为空，无法计算净值。")
        processed_df = add_position_and_returns_close_auto(df)
        if cfg.run.risk_control:
            processed_df = apply_risk_control(
                processed_df,
                warn_dd=cfg.run.risk_warn_dd,
                danger_dd=cfg.run.risk_danger_dd,
                lock_dd=cfg.run.risk_lock_dd,
                nv_ratios=nv_ratios,
                dd_ratios=dd_ratios,
            )
        processed[name] = processed_df

    if cfg.run.risk_control:
        _write_risk_summary(processed, store=store, output_folder=output_folder)

    if not processed:
        raise ValueError("processed 为空，无法合并净值。")

    if fast_pipeline:
        store.return_date_with_returns_dict.clear()
        store.return_date_with_returns_dict.update({k: v.copy() for k, v in processed.items()})

    dfs = []
    for name, df in processed.items():
        if df is None or df.empty:
            raise ValueError(f"{name}: processed df 为空。")
        if "trade_date" not in df.columns or "net_value" not in df.columns:
            raise KeyError(f"{name}: 缺少 trade_date/net_value 列，无法合并净值。")

        temp = df.loc[:, ["trade_date", "net_value"]].copy()
        temp["trade_date"] = pd.to_datetime(temp["trade_date"], errors="raise").dt.normalize()
        temp = temp.sort_values("trade_date", kind="mergesort").reset_index(drop=True)
        temp["net_value"] = pd.to_numeric(temp["net_value"], errors="raise")
        temp = temp.drop_duplicates(subset=["trade_date"], keep="last")
        temp = temp.set_index("trade_date")
        temp = temp.rename(columns={"net_value": f"{name}_with_returns_net_value"})
        dfs.append(temp)

    if not dfs:
        raise ValueError("dfs 为空，无法合并净值。")

    merged = pd.concat(dfs, axis=1, sort=True).sort_index()
    value_cols = list(merged.columns)
    merged[value_cols] = merged[value_cols].apply(pd.to_numeric, errors="raise").ffill()
    merged["sum_net_value"] = merged[value_cols].mean(axis=1, skipna=True)

    out = merged.reset_index().rename(columns={"index": "trade_date"})

    store.merged_net_value_df = out.copy()

    if write_file and (not fast_pipeline):
        out_dir = output_folder or str(cfg.paths.net_value_unique_date)
        os.makedirs(out_dir, exist_ok=True)
        output_path = os.path.join(out_dir, "merged_net_value_with_sum.csv")
        out.to_csv(output_path, index=False)
        print(f"已成功保存合并文件到: {output_path}")
    elif fast_pipeline:
        print("已完成净值合并（fast_pipeline=1：输出写入内存 merged_net_value_df）")

    return out


def plot_net_value(df, win_rates=None):
    import pandas as pd
    from plotly.subplots import make_subplots
    import plotly.graph_objects as go

    df = df.copy()
    df["trade_date_str"] = pd.to_datetime(df["trade_date"]).dt.strftime("%y-%m-%d")

    if "utilization_rate" in df.columns and df["utilization_rate"].max() > 1:
        df["utilization_rate"] = df["utilization_rate"] / 100.0

    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        row_heights=[0.7, 0.3],
        vertical_spacing=0.05,
        subplot_titles=("净值走势图", "资金利用率"),
    )

    for col in df.columns:
        if col not in ("trade_date", "trade_date_str", "utilization_rate"):
            if isinstance(win_rates, dict) and "日胜率" in win_rates:
                legend_name = col
            else:
                if isinstance(win_rates, dict) and col in win_rates:
                    raw = win_rates[col]
                    rate = raw * 100 if raw <= 1 else raw
                    legend_name = f"{col} | 胜率 {rate:.1f}%"
                else:
                    legend_name = col

            fig.add_trace(
                go.Scatter(
                    x=df["trade_date_str"],
                    y=df[col],
                    mode="lines",
                    name=legend_name,
                ),
                row=1,
                col=1,
            )

    if "utilization_rate" in df.columns:
        fig.add_trace(
            go.Bar(
                x=df["trade_date_str"],
                y=df["utilization_rate"],
                name="资金利用率",
                opacity=0.6,
            ),
            row=2,
            col=1,
        )

    main_title = "净值与资金利用率"
    subtitle = ""
    if isinstance(win_rates, dict):
        if "日胜率" in win_rates:
            parts = []
            for key in ("日胜率", "周胜率", "月胜率", "最大回撤"):
                if key in win_rates:
                    parts.append(f"{key}: {win_rates[key]:.2f}%")
            subtitle = " | ".join(parts)
        else:
            parts = []
            for k, raw in win_rates.items():
                rate = raw * 100 if raw <= 1 else raw
                parts.append(f"{k}: {rate:.1f}%")
            subtitle = " | ".join(parts)

    title_text = f"{main_title}<br><sup>{subtitle}</sup>" if subtitle else main_title

    fig.update_layout(
        title=dict(text=title_text, x=0.5),
        template="plotly",
        hovermode="x unified",
        showlegend=True,
    )

    n = len(df)
    step = max(1, n // 10)
    tickvals = df["trade_date_str"].iloc[::step].tolist()

    fig.update_xaxes(
        title_text="日期",
        type="category",
        tickmode="array",
        tickvals=tickvals,
    )

    fig.update_yaxes(title_text="净值", row=1, col=1)
    fig.update_yaxes(title_text="资金利用率", tickformat=".0%", row=2, col=1)

    fig.show()


def save_net_value_date(*, store: MemoryStore | None = None):
    print("开始处理组合净值...")
    cfg = get_config()
    fast_pipeline = bool(cfg.run.fast_pipeline)
    store = store or get_store()
    nv_ratios, dd_ratios = _get_risk_ratios(cfg)
    input_folder = str(cfg.paths.return_date)
    output_folder = str(cfg.paths.return_date_with_returns)

    if fast_pipeline:
        processed_summary = {}
        store.return_date_with_returns_dict.clear()
        for name in sorted(store.return_date_dict.keys(), key=str.casefold):
            df = store.return_date_dict.get(name)
            if df is None or df.empty:
                raise ValueError(f"{name}: return_date 为空，无法计算净值。")
            processed = add_position_and_returns_close_auto(df)
            if cfg.run.risk_control:
                processed = apply_risk_control(
                    processed,
                    warn_dd=cfg.run.risk_warn_dd,
                    danger_dd=cfg.run.risk_danger_dd,
                    lock_dd=cfg.run.risk_lock_dd,
                    nv_ratios=nv_ratios,
                    dd_ratios=dd_ratios,
                )
                processed_summary[name] = processed
            store.return_date_with_returns_dict[name] = processed
        if cfg.run.risk_control:
            _write_risk_summary(processed_summary, store=store, output_folder=output_folder)
        print("计算最终净值（fast_pipeline=1：输出写入内存）")
        merge_net_value_by_trade_date(store=store)
        print("净值数据处理完成（已写入 merged_net_value_df）")
        return

    os.makedirs(output_folder, exist_ok=True)

    processed_summary = {}
    for file in sorted(os.listdir(input_folder), key=str.casefold):
        if file.lower().endswith((".csv", ".xls", ".xlsx")):
            input_path = os.path.join(input_folder, file)

            filename, ext = os.path.splitext(file)
            output_filename = f"{filename}_with_returns.csv"
            output_path = os.path.join(output_folder, output_filename)

            if ext.lower() == ".csv":
                df = pd.read_csv(input_path)
            else:
                df = pd.read_excel(input_path)
            df_processed = add_position_and_returns_close_auto(df)
            if cfg.run.risk_control:
                df_processed = apply_risk_control(
                    df_processed,
                    warn_dd=cfg.run.risk_warn_dd,
                    danger_dd=cfg.run.risk_danger_dd,
                    lock_dd=cfg.run.risk_lock_dd,
                    nv_ratios=nv_ratios,
                    dd_ratios=dd_ratios,
                )
                processed_summary[filename] = df_processed
            df_processed.to_csv(output_path, index=False)
            print(f"处理完成：{file}")
    if cfg.run.risk_control:
        _write_risk_summary(processed_summary, store=store, output_folder=output_folder)
    print("计算最终净值")
    merge_net_value_by_trade_date(store=store)
    print("净值数据处理完成")
