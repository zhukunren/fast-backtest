# 生成板块：概念股字典
from __future__ import annotations

import pandas as pd

from data.data_loader import (
    read_thsindex_daily_from_mysql,
    read_thsindex_member_from_mysql,
)


def load_ths_index_member_dict(csv_path: str, *, fetch_members: bool = False) -> dict[str, list[str]]:
    """
    读取同花顺指数列表，并按需加载成分股。

    参数:
        csv_path: 包含 index_code/type/exchange 的 CSV 路径
        fetch_members: 是否从 MySQL 读取成分股（默认 False，加速场景直接跳过）
    """
    df = pd.read_csv(csv_path, encoding="utf-8")

    required_cols = {"index_code", "type", "exchange"}
    missing = required_cols - set(df.columns)
    if missing:
        raise KeyError(f"ths_index.csv 缺少必要列: {sorted(missing)}")

    # 仅保留 A 股正常指数，保持确定性排序
    df = df[(df["type"] == "N") & (df["exchange"] == "A")]
    ths_index_codes = sorted(
        df["index_code"].dropna().astype(str).unique().tolist(),
        key=str.casefold,
    )

    if not fetch_members:
        # 返回空列表占位，避免不必要的 DB I/O
        return {code: [] for code in ths_index_codes}

    ths_index_member_dict: dict[str, list[str]] = {}
    for ths_index_code in ths_index_codes:
        try:
            members_df = read_thsindex_member_from_mysql(ths_index_code)
            if "stock_code" not in members_df.columns:
                print(f"ths_index_code={ths_index_code} 缺少 stock_code 列")
                continue
            ths_index_member_dict[ths_index_code] = (
                members_df["stock_code"].dropna().astype(str).tolist()
            )
        except Exception as e:  # noqa: BLE001 - 保留诊断信息
            print(f"Error loading {ths_index_code}: {e}")
            continue

    return ths_index_member_dict


def _compute_black_ok(df: pd.DataFrame, ths_index_code: str) -> pd.Series | None:
    """
    在已经按 trade_date 排序后的 df 上计算 black_ok 序列。
    """
    if df.empty:
        print(f"ths_index_code={ths_index_code} 没有数据")
        return None
    if "trade_date" not in df.columns:
        print(f"ths_index_code={ths_index_code} 缺少 trade_date 列")
        return None
    if "close" not in df.columns:
        print(f"ths_index_code={ths_index_code} 缺少 close 列")
        return None

    df = df[["trade_date", "close"]].copy()
    if not pd.api.types.is_datetime64_any_dtype(df["trade_date"]):
        df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce")
    df.dropna(subset=["trade_date"], inplace=True)
    df.sort_values("trade_date", kind="mergesort", inplace=True)
    df.drop_duplicates(subset=["trade_date"], keep="first", inplace=True)

    if pd.api.types.is_numeric_dtype(df["close"]):
        close = df["close"]
    else:
        close = pd.to_numeric(df["close"], errors="coerce")
    if close.isna().all():
        print(f"ths_index_code={ths_index_code} close 列全部无法解析为数值")
        return None

    ma60 = close.rolling(window=60, min_periods=60).mean()
    ma20 = close.rolling(window=20, min_periods=20).mean()
    black_ok = (close > ma60) & (ma20 > ma60)

    return pd.Series(
        black_ok.to_numpy(),
        index=df["trade_date"].to_numpy(),
        name=ths_index_code,
    )


def black_ok(ths_index_member_dict: dict[str, list[str]], start_date: str, end_date: str) -> pd.DataFrame:
    """计算符合条件的日期——板块 df"""
    black_ok_list: list[pd.Series] = []
    ths_index_codes = sorted(ths_index_member_dict.keys(), key=str.casefold)

    for ths_index_code in ths_index_codes:
        try:
            df = read_thsindex_daily_from_mysql(
                ths_index_code,
                start_date,
                end_date,
                columns=["trade_date", "close"],
            )
        except Exception as e:  # noqa: BLE001 - 保留诊断信息
            print(f"Error processing {ths_index_code}: {e}")
            continue

        series = _compute_black_ok(df, ths_index_code)
        if series is not None:
            black_ok_list.append(series)

    if not black_ok_list:
        return pd.DataFrame()

    data = pd.concat(black_ok_list, axis=1)
    data.reset_index(inplace=True)
    data.rename(columns={"index": "trade_date"}, inplace=True)
    return data


if __name__ == "__main__":
    ths_index_member_dict = load_ths_index_member_dict(
        r"D:\项目\急速回测_重构版\ths_index.csv",
        fetch_members=False,
    )
    df = black_ok(ths_index_member_dict, "2020-01-01", "2025-06-01")
    print(df)
