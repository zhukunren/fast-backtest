"""One process for a native-engine comparison on a common synthetic account task."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STUDY = ROOT / "output/paper_q2_20261028"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def production(folder, fixture, output, core):
    sys.path.insert(0, str(core))
    os.chdir(core)
    os.environ.update(
        {
            "LOCAL_DATA_DIR": str(folder),
            "STOCK_BASIC_PATH": str(folder / "stock_basic.csv"),
            "TRADE_CALENDAR_PATH": str(folder / "trade_calendar.csv"),
            "PRICE_PANEL_SOURCE": "parquet",
            "PRICE_PANEL_PATH": str(folder / "stock_daily.parquet"),
            "BENCHMARK_CODE": "999999.SH",
            "BENCHMARK_SOURCE_CODES": "999999.SH",
            "RUN_QUIET": "1",
            "PLOT_NET_VALUE": "0",
            "CLEAR_ALL_TABLES": "0",
        }
    )
    import numpy as np
    import pandas as pd

    from app.backtest_session_service import run_backtest_session
    from app.runtime_request import SessionRequest
    from config import apply_config_overrides, get_config
    from strategies.api import load_strategy_descriptor
    from tools.agent_strategy_backtest import build_backtest_overrides

    def evaluate(period, label):
        source = folder / f"strategy_p{period}.py"
        installed = core / "strategy_library/generated/q2_benchmark_native.py"
        installed.write_bytes(source.read_bytes())
        module = "strategy_library.generated.q2_benchmark_native"
        extra = {
            "run.run_mode": "curve",
            "portfolio.engine": "broker",
            "portfolio.initial_capital": 1000000.0,
            "portfolio.position_size_method": "equal",
            "portfolio.max_positions": 1,
            "portfolio.max_single_position_pct": 1.0,
            "portfolio.max_gross_exposure": 1.0,
            "portfolio.cash_buffer_pct": 0.0,
            "portfolio.allow_partial_fill": True,
            "portfolio.lot_size": 100,
            "portfolio.enable_group_diversify": False,
            "portfolio.empty_reentry_mode": "fill_all",
            "portfolio.force_close_mode": "mark_to_market",
            "run.signal_available_at": "after_close",
            "run.exec_buy_timing": "next_open",
            "run.exec_sell_timing": "next_open",
            "run.exec_shift_t1": True,
            "run.exec_allow_intraday": False,
            "run.exec_allow_after_hours_fixed_price_sell": False,
            "backtest.offset_days": 0,
            "backtest.exclude_st": False,
            "backtest.exclude_bj": True,
            "backtest.universe_prefixes": "300,301,688",
            "backtest.benchmark_code": "999999.SH",
            "backtest.benchmark_source_codes": "999999.SH",
            "transaction_cost.enable": False,
            "transaction_cost.commission_rate": 0.0,
            "transaction_cost.min_commission": 0.0,
            "transaction_cost.stamp_duty_rate": 0.0,
            "transaction_cost.slippage_bps": 0.0,
            "trade_constraints.enable_volume_limit": False,
            "performance.kernel_threads": 1,
            "performance.net_value_jit": True,
            "performance.state_machine_jit": True,
            "panel.incomplete_ohlcv_policy": "reject",
        }
        overrides = build_backtest_overrides(
            module=module,
            start_time=fixture["start"],
            end_time=fixture["end"],
            output_dir=output / label,
            panel_source="parquet",
            panel_path=str(folder / "stock_daily.parquet"),
            profile_timing=True,
            extra_overrides=extra,
        )
        cfg = apply_config_overrides(get_config(reload=True), overrides)
        descriptor = load_strategy_descriptor(module)
        request = SessionRequest.from_config(
            cfg, stock_code_list=tuple(fixture["codes"]), descriptor=descriptor, artifact_policy="none"
        )
        outcome = run_backtest_session(request, raw_print=lambda *args, **kwargs: None, print_summary=False)
        execution = outcome.result.payload.execution
        daily = execution.daily_state_df.sort_values("trade_date", kind="mergesort")
        dates = pd.to_datetime(daily["trade_date"]).dt.strftime("%Y-%m-%d").tolist()
        code_indices = {code: index for index, code in enumerate(fixture["codes"])}
        date_indices = {date: index for index, date in enumerate(dates)}
        positions = np.zeros((len(dates), len(code_indices)), dtype=np.int64)
        for snapshot in execution.daily_position_snapshots:
            day = pd.Timestamp(snapshot["trade_date"]).strftime("%Y-%m-%d")
            for position in snapshot["positions"]:
                positions[date_indices[day], code_indices[position["stock_code"]]] = int(position["qty"])
        fills = [
            [
                pd.Timestamp(row.trade_date).strftime("%Y-%m-%d"),
                row.stock_code,
                row.side,
                int(row.qty),
                float(row.price),
            ]
            for row in execution.fills_df.itertuples()
        ]
        return {
            "dates": dates,
            "cash": daily["cash"].to_numpy(),
            "equity": daily["equity"].to_numpy(),
            "positions": positions,
            "fills": fills,
        }, dict(outcome.result.timings_sec)

    return evaluate


def backtrader_adapter(frame, codes):
    import backtrader as bt
    import numpy as np

    class Strategy(bt.Strategy):
        params = (("period", 42),)

        def __init__(self):
            self.rows, self.fills = [], []

        def next_open(self):
            # The decision uses only the previous bar index. Today's opening
            # quote is used solely for executable lot sizing, as in the oracle.
            prior = len(self) - 1
            if prior % self.p.period == 20:
                for data in self.datas:
                    if self.getposition(data).size:
                        self.close(data=data)
            if prior % self.p.period == 0 and not any(self.getposition(d).size for d in self.datas):
                data = self.datas[(prior // self.p.period) % len(self.datas)]
                size = int(self.broker.getcash() // (float(data.open[0]) * 100)) * 100
                if size:
                    self.buy(data=data, size=size)

        def next(self):
            self.rows.append(
                (
                    self.datetime.date().isoformat(),
                    self.broker.getcash(),
                    self.broker.getvalue(),
                    [self.getposition(d).size for d in self.datas],
                )
            )

        def notify_order(self, order):
            if order.status == order.Completed:
                self.fills.append(
                    [
                        bt.num2date(order.executed.dt).date().isoformat(),
                        order.data._name,
                        "buy" if order.isbuy() else "sell",
                        int(abs(order.executed.size)),
                        float(order.executed.price),
                    ]
                )

    def evaluate(period, label):
        cerebro = bt.Cerebro(cheat_on_open=True, stdstats=False)
        cerebro.broker.setcash(1000000.0)
        cerebro.broker.setcommission(commission=0.0)
        for code in codes:
            single = frame.loc[frame.stock_code == code].set_index("trade_date").sort_index()
            cerebro.adddata(bt.feeds.PandasData(dataname=single), name=code)
        cerebro.addstrategy(Strategy, period=period)
        strategy = cerebro.run()[0]
        return {
            "dates": [row[0] for row in strategy.rows],
            "cash": np.asarray([row[1] for row in strategy.rows]),
            "equity": np.asarray([row[2] for row in strategy.rows]),
            "positions": np.asarray([row[3] for row in strategy.rows]),
            "fills": strategy.fills,
        }, {}

    return evaluate


def vectorbt_adapter(frame, codes, engine):
    import numpy as np
    import vectorbt as vbt

    def evaluate(period, label):
        opened = (
            frame.pivot(index="trade_date", columns="stock_code", values="open").reindex(columns=codes).sort_index()
        )
        close = frame.pivot(index="trade_date", columns="stock_code", values="close").reindex(
            index=opened.index, columns=codes
        )
        size = np.full(close.shape, np.nan)
        for day in range(1, len(close)):
            prior = day - 1
            if prior % period == 20:
                size[day, :] = -np.inf
            if prior % period == 0:
                size[day, (prior // period) % len(codes)] = np.inf
        portfolio = vbt.Portfolio.from_orders(
            close,
            size=size,
            price=opened,
            size_type="amount",
            direction="longonly",
            fees=0,
            fixed_fees=0,
            slippage=0,
            size_granularity=100,
            init_cash=1000000.0,
            cash_sharing=True,
            group_by=True,
            call_seq="default",
            engine=engine,
        )
        records = portfolio.orders.records_arr
        fills = [
            [
                str(opened.index[int(row["idx"])].date()),
                codes[int(row["col"])],
                "buy" if int(row["side"]) == 0 else "sell",
                int(row["size"]),
                float(row["price"]),
            ]
            for row in records
        ]
        return {
            "dates": [str(date.date()) for date in opened.index],
            "cash": np.asarray(portfolio.cash()).reshape(-1),
            "equity": np.asarray(portfolio.value()).reshape(-1),
            "positions": np.asarray(portfolio.assets()).reshape(close.shape),
            "fills": fills,
        }, {}

    return evaluate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--method", choices=("jshs", "backtrader", "vectorbt_numba", "vectorbt_rust"), required=True)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    folder, output = args.fixture.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    started = time.perf_counter()
    os.environ.update(
        {
            key: "1"
            for key in (
                "OMP_NUM_THREADS",
                "MKL_NUM_THREADS",
                "OPENBLAS_NUM_THREADS",
                "NUMEXPR_NUM_THREADS",
                "NUMBA_NUM_THREADS",
                "KERNEL_THREADS",
            )
        }
    )
    cache = output / "numba_cache"
    cache.mkdir(exist_ok=False)
    os.environ["NUMBA_CACHE_DIR"] = str(cache)
    result = {
        "method": args.method,
        "status": "failed",
        "runs": [],
        "fixture": str(folder),
        "numba_cache_dir": str(cache),
        "cache_empty_before_imports": not any(cache.iterdir()),
        "worker_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    try:
        import psutil

        if psutil.virtual_memory().available < 1024**3:
            result["status"] = "deferred_resource"
            return 2
        if args.method.startswith("vectorbt"):
            sys.path.insert(0, str(STUDY / "baseline_deps"))
        else:
            sys.path.append(str(STUDY / "baseline_deps"))
        import numpy as np
        import pandas as pd

        fixture = read(folder / "fixture.json")
        if hashlib.sha256((folder / "stock_daily.parquet").read_bytes()).hexdigest() != fixture["panel_sha256"]:
            raise ValueError("synthetic input changed")
        if args.method == "jshs":
            protocol = read(STUDY / "formal/protocol.json")
            evaluate = production(folder, fixture, output, Path(protocol["source"]["source_root"]))
        else:
            frame = pd.read_parquet(folder / "stock_daily.parquet").sort_values(
                ["stock_code", "trade_date"], kind="mergesort"
            )
            evaluate = (
                backtrader_adapter(frame, fixture["codes"])
                if args.method == "backtrader"
                else vectorbt_adapter(frame, fixture["codes"], args.method.removeprefix("vectorbt_"))
            )
        result["setup_sec"] = time.perf_counter() - started
        if "numba" in sys.modules:
            actual_cache = Path(sys.modules["numba"].config.CACHE_DIR).resolve()
            if actual_cache != cache:
                raise ValueError(f"Numba cache escaped the fresh process directory: {actual_cache}")
        result["versions"] = {"python": sys.version, "numpy": np.__version__, "pandas": pd.__version__}
        for module in ("backtrader", "vectorbt", "numba"):
            if module in sys.modules:
                result["versions"][module] = getattr(sys.modules[module], "__version__", "unknown")
        for label, period in (("first", 42), ("warm", 42), ("modified", 43), ("modified_warm", 43)):
            start = time.perf_counter()
            actual, stages = evaluate(period, label)
            elapsed = time.perf_counter() - start
            if "numba" in sys.modules and Path(sys.modules["numba"].config.CACHE_DIR).resolve() != cache:
                raise ValueError("runtime changed the Numba cache directory")
            expected = read(folder / f"oracle_p{period}.json")
            exact = {
                key: bool(np.array_equal(np.asarray(actual[key]), np.asarray(expected[key])))
                for key in ("cash", "equity", "positions")
            }
            exact["dates"] = actual["dates"] == expected["dates"]
            exact["fills"] = actual["fills"] == expected["fills"]
            portable = {
                key: value.tolist() if isinstance(value, np.ndarray) else value for key, value in actual.items()
            }
            (output / f"{label}_account.json").write_text(json.dumps(portable, separators=(",", ":")), encoding="utf-8")
            result["runs"].append(
                {
                    "label": label,
                    "period": period,
                    "wall_sec": elapsed,
                    "exact": exact,
                    "stage_timings_sec": stages,
                    "cache_file_count": len(list(cache.rglob("*.nbi"))),
                }
            )
            if not all(exact.values()):
                raise ValueError(f"oracle mismatch: {exact}")
        result["status"] = "completed"
        return 0
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
        (output / "traceback.log").write_text(traceback.format_exc(), encoding="utf-8")
        return 1
    finally:
        result["worker_wall_sec"] = time.perf_counter() - started
        (output / "measurement.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
