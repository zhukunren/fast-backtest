"""Per-symbol orchestration and CLI for :mod:`tools.updata_localdata`."""
from __future__ import annotations

import argparse
import re
import time
from datetime import datetime
from threading import Lock
from typing import Any

import pandas as pd
import tushare as ts
from joblib import delayed

_ROOT_CONTEXT: Any = None


def _sync_runtime_to_root(*names: str) -> None:
    if _ROOT_CONTEXT is None:
        return
    namespace = globals()
    for name in names:
        setattr(_ROOT_CONTEXT, name, namespace[name])


_effective_max_workers: Any = None
_format_date_list: Any = None
_INDUSTRY_MAPS: Any = None
_joblib_parallel: Any = None
_log: Any = None
_NAME_MAPS: Any = None
_warm_symbol_meta: Any = None
API_MAX_CONCURRENCY: Any = None
CHECK_MISSING_GAPS: Any = None
DB_POOLS: Any = None
get_db_name: Any = None
get_effective_start_date: Any = None
get_etf_list: Any = None
get_open_trade_dates: Any = None
get_stock_list: Any = None
inspect_missing_trade_dates: Any = None
merge_on_trade_date: Any = None
normalize_trade_date_df: Any = None
prepare_bar_df: Any = None
pro: Any = None
read_existing_trade_dates: Any = None
run_step: Any = None
safe_table_name: Any = None
StepSpec: Any = None
tqdm: Any = None
TRADE_CAL_EXCHANGE: Any = None
ts_call_range: Any = None
TS_MAX_ROWS_EXT: Any = None
write_df_to_mysql: Any = None
DRY_RUN: Any = None

def update_database(symbol_code, start_date, end_date, symbol_type='stock',
                    week_freq='W-FRI', align_periods=True):
    """
    更新单只标的的数据到 MySQL：
    1) 先更新 df_daily（主行情底表，仅写 TuShare 原始日线列）
    2) 底表写入成功后，再按接口顺序补充其它日频列（每步带重试）
    """
    symbol_type = symbol_type.lower()
    assert symbol_type in ('stock', 'index', 'etf'), "symbol_type 必须是 'stock'、'index' 或 'etf'"

    db_name = get_db_name(symbol_type)
    table = safe_table_name(symbol_code)

    end_ts = pd.to_datetime(end_date, format='%Y%m%d', errors='coerce')
    if pd.isna(end_ts):
        raise ValueError(f"end_date 无法解析：{end_date}")
    end_ts = end_ts.normalize()

    gap_info = {
        'scan_start': None,
        'scan_end': None,
        'expected_count': 0,
        'existing_count': 0,
        'missing_dates': [],
        'suspended_dates': [],
    }

    if not DRY_RUN:
        conn = None
        try:
            if db_name not in DB_POOLS.pools:
                DB_POOLS.init_pool(db_name)
            conn = DB_POOLS.get(db_name)

            eff_start, latest_dt = get_effective_start_date(
                conn, db_name, table, symbol_code, start_date, week_freq=week_freq
            )
            gap_info = inspect_missing_trade_dates(
                conn, db_name, table, symbol_code, symbol_type, start_date, end_date, latest_dt
            )
            gap_dates = gap_info['missing_dates']
            if gap_dates:
                _log(
                    f"[{symbol_code}] 缺口扫描 {gap_info['scan_start']:%Y-%m-%d}~{gap_info['scan_end']:%Y-%m-%d}："
                    f"交易日 {gap_info['expected_count']}，库内 {gap_info['existing_count']}，"
                    f"需回补 {len(gap_dates)} 个 -> {_format_date_list(gap_dates)}"
                )
            if gap_info['suspended_dates']:
                _log(
                    f"[{symbol_code}] 缺口中有 {len(gap_info['suspended_dates'])} 个停牌日已排除："
                    f"{_format_date_list(gap_info['suspended_dates'])}"
                )
            if latest_dt is not None:
                latest_ts = pd.to_datetime(latest_dt).normalize()
                if latest_ts >= end_ts and not gap_dates:
                    _log(
                        f"[{symbol_code}] 最新 trade_date={latest_ts:%Y-%m-%d} >= 目标 end_date={end_ts:%Y-%m-%d}，"
                        "且未发现缺口，跳过"
                    )
                    return
            eff_start_dt = datetime.strptime(eff_start, '%Y%m%d').date()
            if gap_dates:
                eff_start_dt = min(eff_start_dt, gap_dates[0])
                _log(
                    f"[{symbol_code}] 本次更新起点调整为 {eff_start_dt:%Y-%m-%d}"
                    f"（增量起点 {eff_start}，最早缺口 {gap_dates[0]:%Y-%m-%d}）"
                )
            start_date = eff_start_dt.strftime('%Y%m%d')
        finally:
            if conn is not None:
                DB_POOLS.put(db_name, conn)

    _warm_symbol_meta(symbol_type)
    name_val = _NAME_MAPS.get(symbol_type, {}).get(symbol_code, '未知')
    industry_val = _INDUSTRY_MAPS.get(symbol_type, {}).get(symbol_code)

    asset = 'E' if symbol_type == 'stock' else ('I' if symbol_type == 'index' else 'FD')
    df_daily = ts_call_range(
        ts.pro_bar, ts_code=symbol_code,
        start_date=start_date, end_date=end_date, freq='D', asset=asset
    )
    df_daily = prepare_bar_df(df_daily)

    start_ts = pd.to_datetime(start_date, format='%Y%m%d', errors='coerce')
    if pd.notna(start_ts):
        start_ts = start_ts.normalize()
        df_daily = df_daily[df_daily['trade_date'] >= start_ts]
    df_daily = df_daily[df_daily['trade_date'] <= end_ts]

    if df_daily is None or df_daily.empty:
        _log(f"[{symbol_code}] 主行情为空")
        return

    df_daily = df_daily.rename(columns={'vol': 'volume'})
    df_daily['name'] = name_val
    df_daily['industry'] = industry_val
    df_daily['ts_code'] = symbol_code

    base_cols = [
        'ts_code', 'name', 'trade_date',
        'industry',
        'open', 'high', 'low', 'close', 'pre_close', 'change', 'pct_chg',
        'volume', 'amount',
    ]
    base_rows = run_step(
        symbol_code,
        "主行情写库",
        lambda: write_df_to_mysql(symbol_code, db_name, table, df_daily, base_cols),
        required=True,
    )
    _log(f"[{symbol_code}] 主行情更新完成，共 {base_rows} 条")

    if not DRY_RUN and gap_info['missing_dates']:
        conn = None
        try:
            if db_name not in DB_POOLS.pools:
                DB_POOLS.init_pool(db_name)
            conn = DB_POOLS.get(db_name)
            persisted_dates = set(
                read_existing_trade_dates(
                    conn,
                    db_name,
                    table,
                    symbol_code,
                    gap_info['missing_dates'][0].strftime('%Y%m%d'),
                    gap_info['missing_dates'][-1].strftime('%Y%m%d'),
                )
            )
            remaining = [d for d in gap_info['missing_dates'] if d not in persisted_dates]
            if remaining:
                _log(
                    f"[{symbol_code}] 缺口回补后仍缺 {len(remaining)} 个交易日："
                    f"{_format_date_list(remaining)}；可能是停牌或 TuShare 无主行情返回"
                )
            else:
                _log(f"[{symbol_code}] 检测到的 {len(gap_info['missing_dates'])} 个缺失交易日已补齐")
        finally:
            if conn is not None:
                DB_POOLS.put(db_name, conn)

    if symbol_type != 'stock':
        return

    base_dates = df_daily[['trade_date']].copy()

    # 统一用全局 `normalize_trade_date_df` 处理 trade_date/去重

    basic_fields = (
        'trade_date,'
        'turnover_rate,turnover_rate_f,volume_ratio,'
        'pe,pe_ttm,pb,ps,ps_ttm,dv_ratio,dv_ttm,'
        'total_share,float_share,free_share,total_mv,circ_mv'
    )
    def _daily_basic_step():
        df_basic_api = normalize_trade_date_df(
            ts_call_range(
                pro.daily_basic,
                ts_code=symbol_code,
                start_date=start_date,
                end_date=end_date,
                max_rows=TS_MAX_ROWS_EXT,
                fields=basic_fields,
            )
        )
        if df_basic_api.empty:
            raise RuntimeError("daily_basic 返回空")
        df_basic_out = merge_on_trade_date(base_dates, df_basic_api)
        df_basic_out['ts_code'] = symbol_code
        return write_df_to_mysql(
            symbol_code,
            db_name,
            table,
            df_basic_out,
            ['ts_code', 'trade_date',
             'turnover_rate', 'turnover_rate_f', 'volume_ratio',
             'pe', 'pe_ttm', 'pb', 'ps', 'ps_ttm', 'dv_ratio', 'dv_ttm',
             'total_share', 'float_share', 'free_share', 'total_mv', 'circ_mv'],
        )

    mf_fields = (
        'trade_date,'
        'buy_sm_vol,buy_sm_amount,sell_sm_vol,sell_sm_amount,'
        'buy_md_vol,buy_md_amount,sell_md_vol,sell_md_amount,'
        'buy_lg_vol,buy_lg_amount,sell_lg_vol,sell_lg_amount,'
        'buy_elg_vol,buy_elg_amount,sell_elg_vol,sell_elg_amount,'
        'net_mf_vol,net_mf_amount'
    )
    def _moneyflow_step():
        df_mf_api = normalize_trade_date_df(
            ts_call_range(pro.moneyflow, ts_code=symbol_code, start_date=start_date, end_date=end_date, max_rows=TS_MAX_ROWS_EXT, fields=mf_fields)
        )
        if df_mf_api.empty:
            raise RuntimeError("moneyflow 返回空")
        df_mf = merge_on_trade_date(base_dates, df_mf_api)
        df_mf['ts_code'] = symbol_code
        cols = [
            'ts_code', 'trade_date',
            'buy_sm_vol', 'buy_sm_amount', 'sell_sm_vol', 'sell_sm_amount',
            'buy_md_vol', 'buy_md_amount', 'sell_md_vol', 'sell_md_amount',
            'buy_lg_vol', 'buy_lg_amount', 'sell_lg_vol', 'sell_lg_amount',
            'buy_elg_vol', 'buy_elg_amount', 'sell_elg_vol', 'sell_elg_amount',
            'net_mf_vol', 'net_mf_amount',
        ]
        return write_df_to_mysql(symbol_code, db_name, table, df_mf, cols)

    def _adj_factor_step():
        df_adj_api = normalize_trade_date_df(
            ts_call_range(
                pro.adj_factor,
                ts_code=symbol_code,
                start_date=start_date,
                end_date=end_date,
                max_rows=TS_MAX_ROWS_EXT,
                fields='trade_date,adj_factor',
            )
        )
        if df_adj_api.empty:
            raise RuntimeError("adj_factor 返回空")
        df_adj_out = merge_on_trade_date(base_dates, df_adj_api)
        df_adj_out['ts_code'] = symbol_code
        return write_df_to_mysql(symbol_code, db_name, table, df_adj_out, ['ts_code', 'trade_date', 'adj_factor'])

    def _stk_limit_step():
        df_limit_api = normalize_trade_date_df(
            ts_call_range(
                pro.stk_limit,
                ts_code=symbol_code,
                start_date=start_date,
                end_date=end_date,
                max_rows=TS_MAX_ROWS_EXT,
                fields='trade_date,up_limit,down_limit',
            )
        )
        if df_limit_api.empty:
            raise RuntimeError("stk_limit 返回空")
        df_limit_out = merge_on_trade_date(base_dates, df_limit_api)
        df_limit_out['ts_code'] = symbol_code
        return write_df_to_mysql(symbol_code, db_name, table, df_limit_out, ['ts_code', 'trade_date', 'up_limit', 'down_limit'])

    bak_fields = (
        'trade_date,'
        'pct_change,vol_ratio,turn_over,swing,'
        'selling,buying,'
        'industry,area,'
        'float_mv,avg_price,'
        'strength,activity,avg_turnover,attack,interval_3,interval_6'
    )

    # 表驱动的扩展列更新顺序（可按需在此追加 step）
    step_specs = [
        StepSpec("daily_basic 写库", _daily_basic_step),
        StepSpec("moneyflow 写库", _moneyflow_step),
        StepSpec("adj_factor 写库", _adj_factor_step),
        StepSpec("stk_limit 写库", _stk_limit_step),
        StepSpec(
            "suspend_d 写库",
            lambda: write_df_to_mysql(
                symbol_code,
                db_name,
                table,
                merge_on_trade_date(
                    base_dates,
                    normalize_trade_date_df(
                        ts_call_range(
                            pro.suspend_d,
                            ts_code=symbol_code,
                            start_date=start_date,
                            end_date=end_date,
                            max_rows=TS_MAX_ROWS_EXT,
                            fields='trade_date,suspend_timing,suspend_type',
                        )
                    ),
                ).assign(ts_code=symbol_code),
                ['ts_code', 'trade_date', 'suspend_timing', 'suspend_type'],
            ),
        ),
        StepSpec(
            "margin_detail 写库",
            lambda: write_df_to_mysql(
                symbol_code,
                db_name,
                table,
                merge_on_trade_date(
                    base_dates,
                    normalize_trade_date_df(
                        ts_call_range(
                            pro.margin_detail,
                            ts_code=symbol_code,
                            start_date=start_date,
                            end_date=end_date,
                            max_rows=TS_MAX_ROWS_EXT,
                            fields='trade_date,rzye,rqye,rzmre,rqyl,rzche,rqchl,rqmcl,rzrqye',
                        )
                    ),
                ).assign(ts_code=symbol_code),
                ['ts_code', 'trade_date', 'rzye', 'rqye', 'rzmre', 'rqyl', 'rzche', 'rqchl', 'rqmcl', 'rzrqye'],
            ),
        ),
        StepSpec(
            "bak_daily 写库",
            lambda: write_df_to_mysql(
                symbol_code,
                db_name,
                table,
                merge_on_trade_date(
                    base_dates,
                    normalize_trade_date_df(
                        ts_call_range(
                            pro.bak_daily,
                            ts_code=symbol_code,
                            start_date=start_date,
                            end_date=end_date,
                            max_rows=TS_MAX_ROWS_EXT,
                            fields=bak_fields,
                        )
                    ),
                ).assign(ts_code=symbol_code),
                ['ts_code', 'trade_date',
                 'pct_change', 'vol_ratio', 'turn_over', 'swing', 'selling', 'buying',
                 'industry', 'area', 'float_mv', 'avg_price', 'strength', 'activity',
                 'avg_turnover', 'attack', 'interval_3', 'interval_6'],
            ),
        ),
    ]
    for step in step_specs:
        run_step(symbol_code, step.name, step.fn, required=step.required)

    return


def update_with_retry(code, retries, start_date, end_date, symbol_type, week_freq='W-FRI'):
    """带重试机制的更新封装"""
    for i in range(1, retries + 1):
        try:
            update_database(code, start_date, end_date, symbol_type, week_freq=week_freq, align_periods=True)
            return None
        except Exception as e:
            _log(f"[{code}] 第{i}次失败：{e}，{5 * i}s后重试")
            time.sleep(5 * i)
    return code


def main(start_date, end_date,
         update_stock=True, update_index=False, update_etf=False,
         week_freq='W-FRI', max_workers=API_MAX_CONCURRENCY,
         code_lists: dict[str, list[str]] | None = None):
    """
    主入口：并行更新所选标的类型，并显示进度条。
    """
    if CHECK_MISSING_GAPS:
        cal_dates = get_open_trade_dates(start_date, end_date, exchange=TRADE_CAL_EXCHANGE)
        if cal_dates:
            _log(
                f"[trade_cal] 已缓存 {start_date}~{end_date} 交易日历，"
                f"共 {len(cal_dates)} 个交易日（exchange={TRADE_CAL_EXCHANGE}）"
            )
        else:
            _log(
                f"[trade_cal] {start_date}~{end_date} 交易日历为空，"
                "本轮将退化为仅按最新日期做增量更新"
            )
    lists = {} if code_lists is None else {k: list(v) for k, v in code_lists.items()}
    if code_lists is None:
        if update_stock:
            lists['stock'] = get_stock_list()
        if update_index:
            #lists['index'] = get_index_list()
            lists['index'] = ['000001.SH', '000300.SH', '000905.SH', '399001.SZ', '399006.SZ']
        if update_etf:
            lists['etf'] = get_etf_list()
    for symbol_type, codes in lists.items():
        total = len(codes)
        if not total:
            _log(f"\n{symbol_type}: 无代码，跳过")
            continue

        _warm_symbol_meta(symbol_type)
        effective_workers = _effective_max_workers(max_workers, total)
        if effective_workers != max(1, int(max_workers)):
            _log(
                f"{symbol_type}: max_workers={max_workers} 已收敛到 {effective_workers} "
                f"（任务数={total}，API_MAX_CONCURRENCY={API_MAX_CONCURRENCY}）"
            )

        _log(f"\n开始更新 {symbol_type} 数据，总数：{total}")

        with tqdm(total=total, desc=f"{symbol_type} 更新中", unit="stk", dynamic_ncols=True, leave=True) as pbar:
            pbar_lock = Lock()

            def _one(code):
                res = update_with_retry(code, 3, start_date, end_date, symbol_type, week_freq)
                with pbar_lock:
                    pbar.update(1)
                return res

            results = _joblib_parallel(
                n_jobs=effective_workers,
                tasks=[delayed(_one)(code) for code in codes],
            )
            failed = [c for c in results if c]

        # 对失败的再重试一次（也显示进度）
        if failed:
            _log(f"{symbol_type}: 以下标的更新失败，正在重试（{len(failed)}）")
            with tqdm(total=len(failed), desc=f"{symbol_type} 失败重试", unit="stk", dynamic_ncols=True, leave=True) as pbar2:
                pbar2_lock = Lock()

                def _one_retry(code):
                    res = update_with_retry(code, 2, start_date, end_date, symbol_type, week_freq)
                    with pbar2_lock:
                        pbar2.update(1)
                    return res

                retry_results = _joblib_parallel(
                    n_jobs=effective_workers,
                    tasks=[delayed(_one_retry)(code) for code in failed],
                )
                still_failed = [c for c in retry_results if c]

            if still_failed:
                _log(f"{symbol_type}: 仍失败（{len(still_failed)}）-> 请手动排查：{still_failed}")
                _log(still_failed)
            else:
                _log(f"{symbol_type}: 重试后全部成功 OK")
        else:
            _log(f"{symbol_type}: OK 全部成功")

def _parse_yyyymmdd(s: str) -> str:
    s = str(s).strip()
    if not re.fullmatch(r"\d{8}", s):
        raise argparse.ArgumentTypeError("日期格式必须为 YYYYMMDD")
    return s


def cli_main(argv: list[str] | None = None) -> int:
    """
    命令行入口：优先用于测试/小批量更新。
    - 不传 `--codes` 时：按 stock/index/etf 列表更新（同 main）。
    - 传 `--codes` 时：只更新指定代码（需配合 `--symbol-type`）。
    """
    global DRY_RUN

    p = argparse.ArgumentParser(prog="新版更新数据库.py")
    p.add_argument("--start-date", type=_parse_yyyymmdd, required=True, help="起始日期 YYYYMMDD")
    p.add_argument("--end-date", type=_parse_yyyymmdd, required=True, help="结束日期 YYYYMMDD")
    p.add_argument("--week-freq", default="W-FRI", help="周频对齐方式（默认 W-FRI）")
    p.add_argument(
        "--max-workers",
        type=int,
        default=API_MAX_CONCURRENCY,
        help=f"并发线程数（默认 {API_MAX_CONCURRENCY}，实际不会超过 API_MAX_CONCURRENCY）",
    )
    p.add_argument("--dry-run", action="store_true", help="只拉取，不写 MySQL（也跳过读库判断）")

    g = p.add_mutually_exclusive_group()
    g.add_argument("--stock", action="store_true", help="更新股票（全量）")
    g.add_argument("--index", action="store_true", help="更新指数（全量/示例列表）")
    g.add_argument("--etf", action="store_true", help="更新ETF（全量）")

    p.add_argument("--codes", nargs="*", default=None, help="仅更新指定 ts_code 列表（覆盖全量列表）")
    p.add_argument("--symbol-type", choices=["stock", "index", "etf"], default="stock", help="--codes 的标的类型（默认 stock）")

    args = p.parse_args(argv)

    if args.dry_run:
        DRY_RUN = True
        _sync_runtime_to_root("DRY_RUN")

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
