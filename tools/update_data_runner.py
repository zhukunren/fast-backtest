"""Per-symbol orchestration and CLI for :mod:`tools.update_data`."""

from __future__ import annotations

import argparse
import datetime as dt
import getpass
import os
import re
import time
from dataclasses import dataclass
from threading import Lock
from typing import Any

import pandas as pd
import tushare as ts
from joblib import delayed

from tools import update_data_gaps as _gaps
from tools.update_data_runtime import UpdateRuntime

_RUNTIME: UpdateRuntime | None = None


@dataclass
class UpdateContext:
    symbol_code: str
    start_date: str
    end_date: str
    symbol_type: str
    db_name: str
    table: str
    end_ts: pd.Timestamp
    week_freq: str = "W-FRI"
    gap_info: dict | None = None


@dataclass(frozen=True)
class ExtendedDataSpec:
    name: str
    api_name: str
    fields: str
    columns: tuple[str, ...]
    required: bool = False
    fail_on_empty: bool = True


def configure_runtime(runtime: UpdateRuntime) -> None:
    global _RUNTIME
    _RUNTIME = runtime


def _runtime() -> UpdateRuntime:
    if _RUNTIME is None:
        raise RuntimeError("update runtime is not configured")
    return _RUNTIME


def _gap_runtime() -> _gaps.GapRuntime:
    runtime = _runtime()
    return _gaps.GapRuntime(
        check_missing_gaps=runtime.check_missing_gaps,
        missing_scan_max_days=runtime.missing_scan_max_days,
        trade_cal_exchange=runtime.trade_cal_exchange,
        read_existing_trade_dates=runtime.read_existing_trade_dates,
        get_open_trade_dates=runtime.get_open_trade_dates,
        read_empty_daily_dates=runtime.read_empty_daily_dates,
        get_suspended_trade_dates=get_suspended_trade_dates,
        db_pools=runtime.db_pools,
        get_effective_start_date=runtime.get_effective_start_date,
        log_gap_info=_log_gap_info,
        format_date_list=runtime.format_date_list,
        log=runtime.log,
        dry_run=runtime.dry_run,
    )


def inspect_missing_trade_dates(
    conn,
    db_name: str,
    table: str,
    ts_code: str,
    symbol_type: str,
    user_start: str,
    end_date: str,
    latest_dt: dt.date | None,
) -> dict[str, Any]:
    return _gaps.inspect_missing_trade_dates(
        conn, db_name, table, ts_code, symbol_type, user_start, end_date, latest_dt, runtime=_gap_runtime()
    )


def merge_on_trade_date(left: pd.DataFrame, right: pd.DataFrame) -> pd.DataFrame:
    if right is None or right.empty:
        return left
    if left is None or left.empty:
        return right
    if "trade_date" not in left.columns or "trade_date" not in right.columns:
        return left

    right = right.copy()
    dup_cols = [c for c in right.columns if c != "trade_date" and c in left.columns]
    if dup_cols:
        right = right.drop(columns=dup_cols)
    return pd.merge(left, right, on="trade_date", how="left")


def chunk_iter(seq, size: int):
    for i in range(0, len(seq), size):
        yield seq[i : i + size]


def get_stock_list():
    runtime = _runtime()
    df = runtime.ts_call(
        "stock_basic", exchange="", list_status="L", fields="ts_code,symbol,name,area,industry,list_date"
    )
    if df is None or df.empty:
        return []
    runtime.apply_symbol_meta("stock", df, mark_warm=True)
    df = df.dropna(subset=["ts_code"]).copy()
    df["ts_code"] = df["ts_code"].astype(str)
    return df["ts_code"].tolist()


def get_etf_list():
    runtime = _runtime()
    df = runtime.normalize_etf_basic_df(runtime.ts_call("etf_basic", list_status="L", fields=runtime.etf_basic_fields))
    if df is None or df.empty:
        return []
    runtime.apply_symbol_meta("etf", df, mark_warm=True)
    df = df.dropna(subset=["ts_code"]).copy()
    df["ts_code"] = df["ts_code"].astype(str)
    return df["ts_code"].tolist()


def get_index_list():
    runtime = _runtime()
    df = runtime.ts_call("index_basic", fields="ts_code,name")
    if df is None or df.empty:
        return []
    runtime.apply_symbol_meta("index", df, mark_warm=True)
    df = df.dropna(subset=["ts_code"]).copy()
    df["ts_code"] = df["ts_code"].astype(str)
    return df["ts_code"].tolist()


def _empty_gap_info() -> dict:
    return {
        "scan_start": None,
        "scan_end": None,
        "expected_count": 0,
        "existing_count": 0,
        "missing_dates": [],
        "empty_daily_dates": [],
        "suspended_dates": [],
    }


def _asset_for_symbol_type(symbol_type: str) -> str:
    return "E" if symbol_type == "stock" else ("I" if symbol_type == "index" else "FD")


def _create_update_context(
    symbol_code: str, start_date: str, end_date: str, symbol_type: str, week_freq: str
) -> UpdateContext:
    runtime = _runtime()
    symbol_type = str(symbol_type).lower()
    if symbol_type not in ("stock", "index", "etf"):
        raise ValueError("symbol_type 必须是 'stock'、'index' 或 'etf'")

    end_ts = pd.to_datetime(end_date, format="%Y%m%d", errors="coerce")
    if pd.isna(end_ts):
        raise ValueError(f"end_date 无法解析：{end_date}")

    return UpdateContext(
        symbol_code=str(symbol_code).strip(),
        start_date=str(start_date).strip(),
        end_date=str(end_date).strip(),
        symbol_type=symbol_type,
        db_name=runtime.get_db_name(symbol_type),
        table=runtime.safe_table_name(str(symbol_code).strip()),
        end_ts=end_ts.normalize(),
        week_freq=week_freq,
        gap_info=_empty_gap_info(),
    )


def _log_gap_info(symbol_code: str, gap_info: dict):
    runtime = _runtime()
    gap_dates = gap_info.get("missing_dates") or []
    if gap_dates:
        runtime.log(
            f"[{symbol_code}] 缺口扫描 {gap_info['scan_start']:%Y-%m-%d}~{gap_info['scan_end']:%Y-%m-%d}："
            f"交易日 {gap_info['expected_count']}，库内 {gap_info['existing_count']}，"
            f"需回补 {len(gap_dates)} 个 -> {runtime.format_date_list(gap_dates)}"
        )
    empty_daily_dates = gap_info.get("empty_daily_dates") or []
    if empty_daily_dates:
        runtime.log(
            f"[{symbol_code}] 发现主行情空值 {len(empty_daily_dates)} 个交易日 -> "
            f"{runtime.format_date_list(empty_daily_dates)}"
        )
    suspended_dates = gap_info.get("suspended_dates") or []
    if suspended_dates:
        runtime.log(
            f"[{symbol_code}] 缺口中有 {len(suspended_dates)} 个停牌日已排除："
            f"{runtime.format_date_list(suspended_dates)}"
        )


def _prepare_update_context(ctx: UpdateContext) -> UpdateContext | None:
    return _gaps.prepare_update_context(ctx, runtime=_gap_runtime())


def _fetch_main_daily(ctx: UpdateContext) -> pd.DataFrame:
    runtime = _runtime()
    kwargs = {
        "ts_code": ctx.symbol_code,
        "start_date": ctx.start_date,
        "end_date": ctx.end_date,
        "freq": "D",
        "asset": _asset_for_symbol_type(ctx.symbol_type),
    }
    if runtime.pro_bar_adj:
        kwargs["adj"] = runtime.pro_bar_adj

    df_daily = runtime.prepare_bar_df(runtime.ts_call_range(ts.pro_bar, **kwargs))
    if df_daily.empty:
        return df_daily

    start_ts = pd.to_datetime(ctx.start_date, format="%Y%m%d", errors="coerce")
    if pd.notna(start_ts):
        df_daily = df_daily[df_daily["trade_date"] >= start_ts.normalize()]
    return df_daily[df_daily["trade_date"] <= ctx.end_ts]


def _attach_symbol_meta(ctx: UpdateContext, df_daily: pd.DataFrame) -> pd.DataFrame:
    runtime = _runtime()
    runtime.warm_symbol_meta(ctx.symbol_type)
    df_daily = df_daily.rename(columns={"vol": "volume"}).copy()
    df_daily["name"] = runtime.name_maps.get(ctx.symbol_type, {}).get(ctx.symbol_code, "未知")
    df_daily["industry"] = runtime.industry_maps.get(ctx.symbol_type, {}).get(ctx.symbol_code)
    df_daily["ts_code"] = ctx.symbol_code
    return df_daily


def _write_main_daily(ctx: UpdateContext, df_daily: pd.DataFrame) -> int:
    runtime = _runtime()
    base_cols = [
        "ts_code",
        "name",
        "trade_date",
        "industry",
        "open",
        "high",
        "low",
        "close",
        "pre_close",
        "change",
        "pct_chg",
        "volume",
        "amount",
    ]
    rows = runtime.run_step(
        ctx.symbol_code,
        "主行情写库",
        lambda: runtime.write_df_to_mysql(ctx.symbol_code, ctx.db_name, ctx.table, df_daily, base_cols),
        required=True,
    )
    runtime.log(f"[{ctx.symbol_code}] 主行情更新完成，共 {rows} 条")
    return int(rows or 0)


def _verify_gap_backfill(ctx: UpdateContext) -> None:
    _gaps.verify_gap_backfill(ctx, runtime=_gap_runtime())


def _stock_extended_specs() -> list[ExtendedDataSpec]:
    basic_fields = (
        "trade_date,"
        "turnover_rate,turnover_rate_f,volume_ratio,"
        "pe,pe_ttm,pb,ps,ps_ttm,dv_ratio,dv_ttm,"
        "total_share,float_share,free_share,total_mv,circ_mv"
    )
    mf_fields = (
        "trade_date,"
        "buy_sm_vol,buy_sm_amount,sell_sm_vol,sell_sm_amount,"
        "buy_md_vol,buy_md_amount,sell_md_vol,sell_md_amount,"
        "buy_lg_vol,buy_lg_amount,sell_lg_vol,sell_lg_amount,"
        "buy_elg_vol,buy_elg_amount,sell_elg_vol,sell_elg_amount,"
        "net_mf_vol,net_mf_amount"
    )
    bak_fields = (
        "trade_date,"
        "pct_change,vol_ratio,turn_over,swing,"
        "selling,buying,"
        "industry,area,"
        "float_mv,avg_price,"
        "strength,activity,avg_turnover,attack,interval_3,interval_6"
    )
    return [
        ExtendedDataSpec(
            "daily_basic",
            "daily_basic",
            basic_fields,
            (
                "ts_code",
                "trade_date",
                "turnover_rate",
                "turnover_rate_f",
                "volume_ratio",
                "pe",
                "pe_ttm",
                "pb",
                "ps",
                "ps_ttm",
                "dv_ratio",
                "dv_ttm",
                "total_share",
                "float_share",
                "free_share",
                "total_mv",
                "circ_mv",
            ),
        ),
        ExtendedDataSpec(
            "moneyflow",
            "moneyflow",
            mf_fields,
            (
                "ts_code",
                "trade_date",
                "buy_sm_vol",
                "buy_sm_amount",
                "sell_sm_vol",
                "sell_sm_amount",
                "buy_md_vol",
                "buy_md_amount",
                "sell_md_vol",
                "sell_md_amount",
                "buy_lg_vol",
                "buy_lg_amount",
                "sell_lg_vol",
                "sell_lg_amount",
                "buy_elg_vol",
                "buy_elg_amount",
                "sell_elg_vol",
                "sell_elg_amount",
                "net_mf_vol",
                "net_mf_amount",
            ),
        ),
        ExtendedDataSpec("adj_factor", "adj_factor", "trade_date,adj_factor", ("ts_code", "trade_date", "adj_factor")),
        ExtendedDataSpec(
            "stk_limit",
            "stk_limit",
            "trade_date,up_limit,down_limit",
            ("ts_code", "trade_date", "up_limit", "down_limit"),
        ),
        ExtendedDataSpec(
            "suspend_d",
            "suspend_d",
            "trade_date,suspend_timing,suspend_type",
            ("ts_code", "trade_date", "suspend_timing", "suspend_type"),
            fail_on_empty=False,
        ),
        ExtendedDataSpec(
            "margin_detail",
            "margin_detail",
            "trade_date,rzye,rqye,rzmre,rqyl,rzche,rqchl,rqmcl,rzrqye",
            ("ts_code", "trade_date", "rzye", "rqye", "rzmre", "rqyl", "rzche", "rqchl", "rqmcl", "rzrqye"),
            fail_on_empty=False,
        ),
        ExtendedDataSpec(
            "bak_daily",
            "bak_daily",
            bak_fields,
            (
                "ts_code",
                "trade_date",
                "pct_change",
                "vol_ratio",
                "turn_over",
                "swing",
                "selling",
                "buying",
                "industry",
                "area",
                "float_mv",
                "avg_price",
                "strength",
                "activity",
                "avg_turnover",
                "attack",
                "interval_3",
                "interval_6",
            ),
            fail_on_empty=False,
        ),
    ]


def fetch_and_write_extended_data(ctx: UpdateContext, base_dates: pd.DataFrame, spec: ExtendedDataSpec) -> int:
    runtime = _runtime()
    df_api = normalize_trade_date_df(
        runtime.ts_call_range(
            spec.api_name,
            ts_code=ctx.symbol_code,
            start_date=ctx.start_date,
            end_date=ctx.end_date,
            max_rows=runtime.ts_max_rows_ext,
            fields=spec.fields,
        )
    )
    if df_api.empty:
        if spec.fail_on_empty:
            raise RuntimeError(f"{spec.name} 返回空")
        return 0

    df_out = merge_on_trade_date(base_dates, df_api)
    df_out["ts_code"] = ctx.symbol_code
    return runtime.write_df_to_mysql(ctx.symbol_code, ctx.db_name, ctx.table, df_out, list(spec.columns))


def _update_stock_extended_columns(ctx: UpdateContext, df_daily: pd.DataFrame):
    runtime = _runtime()
    base_dates = df_daily[["trade_date"]].copy()
    for spec in _stock_extended_specs():
        runtime.run_step(
            ctx.symbol_code,
            f"{spec.name} 写库",
            lambda spec=spec: fetch_and_write_extended_data(ctx, base_dates, spec),
            required=spec.required,
        )


def update_database(symbol_code, start_date, end_date, symbol_type="stock", week_freq="W-FRI", align_periods=True):
    """
    更新单只标的的数据到 MySQL：
    1) 先更新 df_daily（主行情底表，仅写 TuShare 原始日线列）
    2) 底表写入成功后，再按接口顺序补充其它日频列（每步带重试）
    """
    ctx = _create_update_context(symbol_code, start_date, end_date, symbol_type, week_freq)
    prepared = _prepare_update_context(ctx)
    if prepared is None:
        return
    ctx = prepared

    df_daily = _fetch_main_daily(ctx)
    if df_daily is None or df_daily.empty:
        _runtime().log(f"[{symbol_code}] 主行情为空")
        return

    df_daily = _attach_symbol_meta(ctx, df_daily)
    _write_main_daily(ctx, df_daily)
    _verify_gap_backfill(ctx)

    if ctx.symbol_type == "stock":
        _update_stock_extended_columns(ctx, df_daily)


def update_with_retry(code, retries, start_date, end_date, symbol_type, week_freq="W-FRI"):
    """带重试机制的更新封装"""
    runtime = _runtime()
    for i in range(1, retries + 1):
        try:
            update_database(code, start_date, end_date, symbol_type, week_freq=week_freq, align_periods=True)
            return None
        except Exception as e:
            runtime.log(f"[{code}] 第{i}次失败：{e}，{5 * i}s后重试")
            time.sleep(5 * i)
    return code


def main(
    start_date,
    end_date,
    update_stock=True,
    update_index=False,
    update_etf=False,
    week_freq="W-FRI",
    max_workers: int | None = None,
    code_lists: dict[str, list[str]] | None = None,
):
    """
    主入口：并行更新所选标的类型，并显示进度条。
    """
    runtime = _runtime()
    worker_limit = runtime.api_max_concurrency if max_workers is None else int(max_workers)
    requested_types = list(code_lists.keys()) if code_lists is not None else []
    if code_lists is None:
        if update_stock:
            requested_types.append("stock")
        if update_index:
            requested_types.append("index")
        if update_etf:
            requested_types.append("etf")
    runtime.preflight_mysql_for_symbol_types(requested_types)

    if runtime.check_missing_gaps:
        cal_dates = runtime.get_open_trade_dates(start_date, end_date, exchange=runtime.trade_cal_exchange)
        if cal_dates:
            runtime.log(
                f"[trade_cal] 已缓存 {start_date}~{end_date} 交易日历，"
                f"共 {len(cal_dates)} 个交易日（exchange={runtime.trade_cal_exchange}）"
            )
        else:
            runtime.log(f"[trade_cal] {start_date}~{end_date} 交易日历为空，本轮将退化为仅按最新日期做增量更新")
    lists = {} if code_lists is None else {k: list(v) for k, v in code_lists.items()}
    if code_lists is None:
        if update_stock:
            lists["stock"] = get_stock_list()
        if update_index:
            # lists['index'] = get_index_list()
            lists["index"] = ["000001.SH", "000300.SH", "000905.SH", "399001.SZ", "399006.SZ"]
        if update_etf:
            lists["etf"] = get_etf_list()
    for symbol_type, codes in lists.items():
        total = len(codes)
        if not total:
            runtime.log(f"\n{symbol_type}: 无代码，跳过")
            continue

        runtime.warm_symbol_meta(symbol_type)
        effective_workers = runtime.effective_max_workers(worker_limit, total)
        if effective_workers != max(1, worker_limit):
            runtime.log(
                f"{symbol_type}: max_workers={worker_limit} 已收敛到 {effective_workers} "
                f"（任务数={total}，API_MAX_CONCURRENCY={runtime.api_max_concurrency}）"
            )

        runtime.log(f"\n开始更新 {symbol_type} 数据，总数：{total}")

        with runtime.tqdm(
            total=total, desc=f"{symbol_type} 更新中", unit="stk", dynamic_ncols=True, leave=True
        ) as pbar:
            pbar_lock = Lock()

            def _one(code):
                res = update_with_retry(code, 3, start_date, end_date, symbol_type, week_freq)
                with pbar_lock:
                    pbar.update(1)
                return res

            results = runtime.joblib_parallel(n_jobs=effective_workers, tasks=[delayed(_one)(code) for code in codes])
            failed = [c for c in results if c]

        # 对失败的再重试一次（也显示进度）
        if failed:
            runtime.log(f"{symbol_type}: 以下标的更新失败，正在重试（{len(failed)}）")
            with runtime.tqdm(
                total=len(failed), desc=f"{symbol_type} 失败重试", unit="stk", dynamic_ncols=True, leave=True
            ) as pbar2:
                pbar2_lock = Lock()

                def _one_retry(code):
                    res = update_with_retry(code, 2, start_date, end_date, symbol_type, week_freq)
                    with pbar2_lock:
                        pbar2.update(1)
                    return res

                retry_results = runtime.joblib_parallel(
                    n_jobs=effective_workers, tasks=[delayed(_one_retry)(code) for code in failed]
                )
                still_failed = [c for c in retry_results if c]

            if still_failed:
                runtime.log(f"{symbol_type}: 仍失败（{len(still_failed)}）-> 请手动排查：{still_failed}")
                runtime.log(still_failed)
            else:
                runtime.log(f"{symbol_type}: 重试后全部成功 OK")
        else:
            runtime.log(f"{symbol_type}: OK 全部成功")


def _parse_yyyymmdd(s: str) -> str:
    s = str(s).strip()
    if not re.fullmatch(r"\d{8}", s):
        raise argparse.ArgumentTypeError("日期格式必须为 YYYYMMDD")
    return s


def _dedupe_cli_tokens(values: list[str]) -> list[str]:
    runtime = _runtime()
    tokens: list[str] = []
    for value in values:
        tokens.extend(runtime.parse_tokens(value))
    seen: set[str] = set()
    deduped: list[str] = []
    for token in tokens:
        if token and token not in seen:
            seen.add(token)
            deduped.append(token)
    return deduped


def _read_required_env_secret(env_name: str | None, option_name: str) -> str:
    name = str(env_name or "").strip()
    if not name:
        raise ValueError(f"{option_name} 需要指定环境变量名")
    value = os.environ.get(name)
    if value is None or value == "":
        raise ValueError(f"{option_name} 指定的环境变量 {name} 未设置或为空")
    return value


def _apply_cli_runtime_overrides(args: argparse.Namespace) -> None:
    runtime = _runtime()

    if args.mysql_host:
        runtime.mysql_host = str(args.mysql_host).strip()
    if args.mysql_port is not None:
        runtime.mysql_port = int(args.mysql_port)
    if args.mysql_user:
        runtime.mysql_user = str(args.mysql_user).strip()
    if args.mysql_charset:
        runtime.mysql_charset = str(args.mysql_charset).strip()
    if args.mysql_stock_db:
        runtime.mysql_stock_db = str(args.mysql_stock_db).strip()
    if args.mysql_index_db:
        runtime.mysql_index_db = str(args.mysql_index_db).strip()
    if args.mysql_etf_db:
        runtime.mysql_etf_db = str(args.mysql_etf_db).strip()

    if args.mysql_password is not None:
        runtime.mysql_password = str(args.mysql_password)
    elif args.mysql_password_env:
        runtime.mysql_password = _read_required_env_secret(args.mysql_password_env, "--mysql-password-env")
    elif args.mysql_password_prompt:
        runtime.mysql_password = getpass.getpass("MySQL password: ")

    token_values: list[str] | None = None
    if args.tushare_tokens is not None:
        token_values = [str(value) for value in args.tushare_tokens]
    elif args.tushare_token_env:
        token_values = [_read_required_env_secret(args.tushare_token_env, "--tushare-token-env")]
    elif args.tushare_token_prompt:
        token_values = [getpass.getpass("TuShare token: ")]

    if token_values is not None:
        tokens = _dedupe_cli_tokens(token_values)
        if not tokens:
            raise ValueError("TuShare token 为空")
        runtime.cli_ts_tokens = tokens
        runtime.ts_tokens = tokens
        runtime.ts_pool = None
    runtime.publish(
        "mysql_host",
        "mysql_port",
        "mysql_user",
        "mysql_password",
        "mysql_charset",
        "mysql_stock_db",
        "mysql_index_db",
        "mysql_etf_db",
        "cli_ts_tokens",
        "ts_tokens",
        "ts_pool",
    )


def cli_main(argv: list[str] | None = None) -> int:
    """
    命令行入口：优先用于测试/小批量更新。
    - 不传 `--codes` 时：按 stock/index/etf 列表更新（同 main）。
    - 传 `--codes` 时：只更新指定代码（需配合 `--symbol-type`）。
    """
    runtime = _runtime()

    p = argparse.ArgumentParser(prog="新版更新数据库.py")
    p.add_argument("--start-date", type=_parse_yyyymmdd, required=True, help="起始日期 YYYYMMDD")
    p.add_argument("--end-date", type=_parse_yyyymmdd, required=True, help="结束日期 YYYYMMDD")
    p.add_argument("--week-freq", default="W-FRI", help="周频对齐方式（默认 W-FRI）")
    p.add_argument(
        "--max-workers",
        type=int,
        default=runtime.api_max_concurrency,
        help=(f"并发线程数（默认 {runtime.api_max_concurrency}，实际不会超过 API_MAX_CONCURRENCY）"),
    )
    p.add_argument("--dry-run", action="store_true", help="只拉取，不写 MySQL（也跳过读库判断）")

    g = p.add_mutually_exclusive_group()
    g.add_argument("--stock", action="store_true", help="更新股票（全量）")
    g.add_argument("--index", action="store_true", help="更新指数（全量/示例列表）")
    g.add_argument("--etf", action="store_true", help="更新ETF（全量）")

    p.add_argument("--codes", nargs="*", default=None, help="仅更新指定 ts_code 列表（覆盖全量列表）")
    p.add_argument(
        "--symbol-type", choices=["stock", "index", "etf"], default="stock", help="--codes 的标的类型（默认 stock）"
    )

    mysql_group = p.add_argument_group("MySQL 运行时覆盖")
    mysql_group.add_argument("--mysql-host", help="MySQL 主机（覆盖配置文件）")
    mysql_group.add_argument("--mysql-port", type=int, help="MySQL 端口（覆盖配置文件）")
    mysql_group.add_argument("--mysql-user", help="MySQL 用户名（覆盖配置文件）")
    mysql_group.add_argument("--mysql-password", help="MySQL 密码（仅本次运行使用）")
    mysql_group.add_argument("--mysql-password-env", help="从指定环境变量读取 MySQL 密码")
    mysql_group.add_argument("--mysql-password-prompt", action="store_true", help="启动后交互式输入 MySQL 密码")
    mysql_group.add_argument("--mysql-charset", help="MySQL 字符集（覆盖配置文件）")
    mysql_group.add_argument("--mysql-stock-db", help="股票库名（覆盖配置文件）")
    mysql_group.add_argument("--mysql-index-db", help="指数库名（覆盖配置文件）")
    mysql_group.add_argument("--mysql-etf-db", help="ETF 库名（覆盖 MYSQL_ETF_DB/默认 etf_data）")

    tushare_group = p.add_argument_group("TuShare 运行时覆盖")
    tushare_group.add_argument(
        "--tushare-token",
        "--ts-token",
        dest="tushare_tokens",
        action="append",
        default=None,
        metavar="TOKEN",
        help="TuShare token；多个 token 可重复传参，或用逗号/空格/分号分隔",
    )
    tushare_group.add_argument("--tushare-token-env", help="从指定环境变量读取 TuShare token")
    tushare_group.add_argument("--tushare-token-prompt", action="store_true", help="启动后交互式输入 TuShare token")

    args = p.parse_args(argv)

    try:
        _apply_cli_runtime_overrides(args)
    except ValueError as exc:
        p.error(str(exc))

    if args.dry_run:
        runtime.dry_run = True
        runtime.publish("dry_run")

    if args.codes:
        code_lists = {args.symbol_type: [str(c).strip() for c in args.codes if c and str(c).strip()]}
        main(
            start_date=args.start_date,
            end_date=args.end_date,
            update_stock=False,
            update_index=False,
            update_etf=False,
            week_freq=args.week_freq,
            max_workers=args.max_workers,
            code_lists=code_lists,
        )
        return 0

    update_stock = True
    update_index = False
    update_etf = False
    if args.stock or args.index or args.etf:
        update_stock = bool(args.stock)
        update_index = bool(args.index)
        update_etf = bool(args.etf)

    main(
        start_date=args.start_date,
        end_date=args.end_date,
        update_stock=update_stock,
        update_index=update_index,
        update_etf=update_etf,
        week_freq=args.week_freq,
        max_workers=args.max_workers,
    )
    return 0


def normalize_trade_date_df(dfx: pd.DataFrame) -> pd.DataFrame:
    """
    将 TuShare “日频风格” DataFrame 规范化：
    - trade_date: YYYYMMDD -> datetime64（归一到 00:00:00）
    - 去重/排序：按 trade_date 取 last
    """
    if dfx is None or dfx.empty or "trade_date" not in dfx.columns:
        return pd.DataFrame()
    dfx = dfx.copy()
    dfx["trade_date"] = pd.to_datetime(dfx["trade_date"], format="%Y%m%d", errors="coerce").dt.normalize()
    dfx = dfx.dropna(subset=["trade_date"])
    dfx = dfx.sort_values("trade_date").drop_duplicates(subset=["trade_date"], keep="last")
    return dfx


def get_suspended_trade_dates(symbol_code: str, start_date: str, end_date: str) -> set[dt.date]:
    runtime = _runtime()
    df_suspend = normalize_trade_date_df(
        runtime.ts_call_range(
            "suspend_d",
            ts_code=symbol_code,
            start_date=start_date,
            end_date=end_date,
            max_rows=runtime.ts_max_rows_ext,
            fields="trade_date",
        )
    )
    if df_suspend.empty:
        return set()
    return {d.date() for d in df_suspend["trade_date"].tolist() if pd.notna(d)}
