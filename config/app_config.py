"""
配置管理模块 - 支持INI文件 + 环境变量覆盖
"""
from __future__ import annotations

import configparser
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import quote_plus


def _parse_bool(value: str, default: bool) -> bool:
    if value is None:
        return default
    s = str(value).strip().lower()
    if s in {"1", "true", "yes", "y", "on"}:
        return True
    if s in {"0", "false", "no", "n", "off"}:
        return False
    raise ValueError(f"无法解析为 bool: {value!r} (支持 1/0, true/false, yes/no, on/off)")


def _parse_int(value: str, default: int) -> int:
    if value is None:
        return default
    s = str(value).strip()
    if s == "":
        raise ValueError("无法解析为 int: 空字符串")
    try:
        return int(s)
    except Exception:
        raise ValueError(f"无法解析为 int: {value!r}") from None


def _parse_float(value: str, default: float) -> float:
    if value is None:
        return default
    s = str(value).strip()
    if s == "":
        raise ValueError("无法解析为 float: 空字符串")
    try:
        return float(s)
    except Exception:
        raise ValueError(f"无法解析为 float: {value!r}") from None


def _pick_env(name: str, fallback: str) -> str:
    if name in os.environ:
        return os.environ.get(name, "")
    return fallback


def _resolve_path(base: Path, raw: str) -> Path:
    p = Path(str(raw).strip())
    if not str(p):
        return base
    if p.is_absolute():
        return p
    return (base / p).resolve()


@dataclass(frozen=True)
class PathConfig:
    repo_root: Path
    data_root: Path
    signal_data: Path
    stock_data: Path
    trade_data: Path
    return_date: Path
    return_date_with_returns: Path
    net_value_unique_date: Path


@dataclass(frozen=True)
class BacktestConfig:
    default_stock_code: str
    start_time: str
    end_time: str
    offset_days: int
    universe_prefixes: tuple[str, ...]
    exclude_bj: bool
    exclude_st: bool


@dataclass(frozen=True)
class RunConfig:
    clear_outputs: bool
    clear_all_tables: bool
    plot_net_value: bool
    compute_metrics: bool
    fast_pipeline: bool
    build_trade_segments: bool
    profile_timing: bool
    quiet: bool
    apply_timing_in_trade_function: bool
    precheck_tradable_topn: bool
    topn_candidate_factor: float
    exec_buy_timing: str
    exec_sell_timing: str
    exec_shift_t1: bool
    exec_allow_intraday: bool
    check_trade_calendar: bool
    trade_calendar_missing_warn_ratio: float
    pydantic_validate: bool
    pydantic_validate_sample: int
    allow_missing_stock_data: bool


@dataclass(frozen=True)
class JoblibConfig:
    n_jobs: int
    batch_size: object  # "auto" | int


@dataclass(frozen=True)
class PerformanceConfig:
    debug_stock_list: bool
    state_machine_jit: bool
    net_value_jit: bool


@dataclass(frozen=True)
class StrategyConfig:
    module: str


@dataclass(frozen=True)
class MysqlConfig:
    host: str
    port: int
    user: str
    password: str
    charset: str
    stock_db: str
    index_db: str
    ths_index_db: str
    ths_index_member_db: str
    driver: str

    def sqlalchemy_url(self, db_name: str) -> str:
        driver = (self.driver or "").strip() or "pymysql"
        user_q = quote_plus(self.user or "")
        pwd = self.password or ""
        pwd_q = quote_plus(pwd) if pwd else ""
        auth = f"{user_q}:{pwd_q}" if pwd else f"{user_q}"
        return f"mysql+{driver}://{auth}@{self.host}:{self.port}/{db_name}?charset={self.charset}"


@dataclass(frozen=True)
class TushareConfig:
    token: str
    exchange: str
    trade_cal_start: str
    trade_cal_end: str


@dataclass(frozen=True)
class AIConfig:
    provider: str
    api_key: str
    model: str
    base_url: str
    temperature: float
    max_tokens: int
    timeout_sec: int
    max_iters: int
    candidates_per_iter: int
    candidate_gen_workers: int
    output_dir: str
    promote_on_success: bool
    static_validate: bool
    min_trades: int
    min_num_days: int


@dataclass(frozen=True)
class TransactionCostConfig:
    enable: bool
    commission_rate: float
    min_commission: float
    stamp_duty_rate: float
    slippage_bps: float
    include_buy_commission: bool
    include_sell_commission: bool


@dataclass(frozen=True)
class PortfolioConfig:
    engine: str
    initial_capital: float
    position_size_method: str
    max_positions: int
    max_single_position_pct: float
    max_gross_exposure: float
    cash_buffer_pct: float
    allow_partial_fill: bool
    lot_size: int


@dataclass(frozen=True)
class TradeConstraintConfig:
    enable_no_trade_day: bool
    enable_limit: bool
    limit_up_pct: float
    limit_down_pct: float
    enable_volume_limit: bool
    max_participation_rate: float
    require_next_bar: bool


@dataclass(frozen=True)
class AppConfig:
    paths: PathConfig
    backtest: BacktestConfig
    run: RunConfig
    joblib: JoblibConfig
    performance: PerformanceConfig
    strategy: StrategyConfig
    mysql: MysqlConfig
    tushare: TushareConfig
    ai: AIConfig
    transaction_cost: TransactionCostConfig
    portfolio: PortfolioConfig
    trade_constraints: TradeConstraintConfig


_CONFIG_CACHE: Optional[AppConfig] = None


def load_config() -> AppConfig:
    # 配置文件查找顺序：config目录 -> 项目根目录
    config_dir = Path(__file__).resolve().parent
    repo_root = config_dir.parent

    parser = configparser.ConfigParser(
        interpolation=None,
        inline_comment_prefixes=("#", ";"),
    )
    parser.read(
        [
            str(config_dir / "config.ini"),
            str(config_dir / "config.local.ini"),
            str(repo_root / "config.ini"),
            str(repo_root / "config.local.ini"),
        ],
        encoding="utf-8",
    )

    # --- paths ---
    data_root_raw = _pick_env("DATA_ROOT", parser.get("paths", "data_root", fallback="."))
    data_root = _resolve_path(repo_root, data_root_raw or ".")

    signal_dir_raw = _pick_env(
        "SIGNAL_DATA_DIR",
        parser.get("paths", "signal_data", fallback="output/signal_data"),
    )
    stock_dir_raw = _pick_env(
        "STOCK_DATA_DIR",
        parser.get("paths", "stock_data", fallback="output/stock_data"),
    )
    trade_dir_raw = _pick_env(
        "TRADE_DATA_DIR",
        parser.get("paths", "trade_data", fallback="output/trade_data"),
    )
    return_dir_raw = _pick_env(
        "RETURN_DATE_DIR",
        parser.get("paths", "return_date", fallback="output/return_date"),
    )
    return_wr_raw = _pick_env(
        "RETURN_DATE_WITH_RETURNS_DIR",
        parser.get("paths", "return_date_with_returns", fallback="output/return_date_with_returns"),
    )
    net_value_raw = _pick_env(
        "NET_VALUE_UNIQUE_DATE_DIR",
        parser.get("paths", "net_value_unique_date", fallback="output/net_value_unique_date"),
    )

    paths = PathConfig(
        repo_root=repo_root,
        data_root=data_root,
        signal_data=_resolve_path(data_root, signal_dir_raw),
        stock_data=_resolve_path(data_root, stock_dir_raw),
        trade_data=_resolve_path(data_root, trade_dir_raw),
        return_date=_resolve_path(data_root, return_dir_raw),
        return_date_with_returns=_resolve_path(data_root, return_wr_raw),
        net_value_unique_date=_resolve_path(data_root, net_value_raw),
    )

    # --- backtest ---
    default_stock_code = _pick_env(
        "DEFAULT_STOCK_CODE",
        parser.get("backtest", "default_stock_code", fallback="688766.SH"),
    ).strip() or "688766.SH"
    start_time = _pick_env("START_TIME", parser.get("backtest", "start_time", fallback="20240101")).strip() or "20240101"
    end_time = _pick_env("END_TIME", parser.get("backtest", "end_time", fallback="20251231")).strip() or "20251231"
    offset_raw = parser.get("backtest", "offset_days", fallback="0")
    if "OFFSET_DAYS" in os.environ:
        offset_raw = os.environ.get("OFFSET_DAYS", "0")
    elif "LOOKBACK_DAYS" in os.environ:
        offset_raw = os.environ.get("LOOKBACK_DAYS", "0")
    offset_raw = str(offset_raw).strip()
    offset_days = _parse_int(offset_raw or "0", 0)
    prefixes_raw = parser.get("backtest", "universe_prefixes", fallback="300,301,688")
    prefixes = tuple([p.strip() for p in str(prefixes_raw).split(",") if p.strip()])
    exclude_bj = _parse_bool(_pick_env("EXCLUDE_BJ", parser.get("backtest", "exclude_bj", fallback="1")), True)
    exclude_st = _parse_bool(_pick_env("EXCLUDE_ST", parser.get("backtest", "exclude_st", fallback="1")), True)

    backtest = BacktestConfig(
        default_stock_code=default_stock_code,
        start_time=start_time,
        end_time=end_time,
        offset_days=offset_days,
        universe_prefixes=prefixes,
        exclude_bj=exclude_bj,
        exclude_st=exclude_st,
    )

    # --- run toggles ---
    run = RunConfig(
        clear_outputs=_parse_bool(_pick_env("CLEAR_OUTPUTS", parser.get("run", "clear_outputs", fallback="0")), False),
        clear_all_tables=_parse_bool(_pick_env("CLEAR_ALL_TABLES", parser.get("run", "clear_all_tables", fallback="0")), False),
        plot_net_value=_parse_bool(_pick_env("PLOT_NET_VALUE", parser.get("run", "plot_net_value", fallback="1")), True),
        compute_metrics=_parse_bool(_pick_env("COMPUTE_METRICS", parser.get("run", "compute_metrics", fallback="1")), True),
        fast_pipeline=_parse_bool(_pick_env("FAST_PIPELINE", parser.get("run", "fast_pipeline", fallback="1")), True),
        build_trade_segments=_parse_bool(_pick_env("BUILD_TRADE_SEGMENTS", parser.get("run", "build_trade_segments", fallback="0")), False),
        profile_timing=_parse_bool(_pick_env("PROFILE_TIMING", parser.get("run", "profile_timing", fallback="0")), False),
        quiet=_parse_bool(_pick_env("RUN_QUIET", parser.get("run", "quiet", fallback="0")), False),
        apply_timing_in_trade_function=_parse_bool(
            _pick_env(
                "APPLY_TIMING_IN_TRADE_FUNCTION",
                parser.get("run", "apply_timing_in_trade_function", fallback="0"),
            ),
            False,
        ),
        precheck_tradable_topn=_parse_bool(
            _pick_env(
                "PRECHECK_TRADABLE_TOPN",
                parser.get("run", "precheck_tradable_topn", fallback="0"),
            ),
            False,
        ),
        topn_candidate_factor=_parse_float(
            _pick_env(
                "TOPN_CANDIDATE_FACTOR",
                parser.get("run", "topn_candidate_factor", fallback="1.0"),
            ),
            1.0,
        ),
        exec_buy_timing=_pick_env("EXEC_BUY_TIMING", parser.get("run", "exec_buy_timing", fallback="next_open")).strip().lower() or "next_open",
        exec_sell_timing=_pick_env("EXEC_SELL_TIMING", parser.get("run", "exec_sell_timing", fallback="signal_close")).strip().lower() or "signal_close",
        exec_shift_t1=_parse_bool(_pick_env("EXEC_SHIFT_T1", parser.get("run", "exec_shift_t1", fallback="1")), True),
        exec_allow_intraday=_parse_bool(_pick_env("EXEC_ALLOW_INTRADAY", parser.get("run", "exec_allow_intraday", fallback="0")), False),
        check_trade_calendar=_parse_bool(
            _pick_env("CHECK_TRADE_CALENDAR", parser.get("run", "check_trade_calendar", fallback="0")),
            False,
        ),
        trade_calendar_missing_warn_ratio=_parse_float(
            _pick_env(
                "TRADE_CALENDAR_MISSING_WARN_RATIO",
                parser.get("run", "trade_calendar_missing_warn_ratio", fallback="0.05"),
            ),
            0.05,
        ),
        pydantic_validate=_parse_bool(
            _pick_env("PYDANTIC_VALIDATE", parser.get("run", "pydantic_validate", fallback="0")),
            False,
        ),
        pydantic_validate_sample=_parse_int(
            _pick_env("PYDANTIC_VALIDATE_SAMPLE", parser.get("run", "pydantic_validate_sample", fallback="200")),
            200,
        ),
        allow_missing_stock_data=_parse_bool(
            _pick_env(
                "ALLOW_MISSING_STOCK_DATA",
                parser.get("run", "allow_missing_stock_data", fallback="0"),
            ),
            False,
        ),
    )

    # --- joblib ---
    n_jobs_raw = _pick_env("N_JOBS", parser.get("joblib", "n_jobs", fallback="auto")).strip().lower()
    if n_jobs_raw in {"", "auto"}:
        n_jobs = os.cpu_count() or 1
    else:
        n_jobs = _parse_int(n_jobs_raw, os.cpu_count() or 1)

    batch_raw = _pick_env("JOBLIB_BATCH_SIZE", parser.get("joblib", "batch_size", fallback="auto")).strip().lower()
    batch_size: object
    if batch_raw in {"", "auto"}:
        batch_size = "auto"
    else:
        batch_size = _parse_int(batch_raw, 1)

    joblib_cfg = JoblibConfig(n_jobs=n_jobs, batch_size=batch_size)

    # --- performance ---
    debug_stock_list = _parse_bool(
        _pick_env("DEBUG_STOCK_LIST", parser.get("performance", "debug_stock_list", fallback="0")),
        False,
    )
    state_machine_jit = _parse_bool(
        _pick_env("STATE_MACHINE_JIT", parser.get("performance", "state_machine_jit", fallback="1")),
        True,
    )
    net_value_jit = _parse_bool(
        _pick_env("NET_VALUE_JIT", parser.get("performance", "net_value_jit", fallback="1")),
        True,
    )

    perf = PerformanceConfig(
        debug_stock_list=debug_stock_list,
        state_machine_jit=state_machine_jit,
        net_value_jit=net_value_jit,
    )

    # --- strategy ---
    strategy_module = _pick_env("STRATEGY_MODULE", parser.get("strategy", "module", fallback="")).strip()
    if not strategy_module:
        strategy_module = "strategies.builtin.rsi30_rsi75d"
    strategy = StrategyConfig(module=strategy_module)

    # --- mysql ---
    mysql_host = _pick_env("MYSQL_HOST", parser.get("mysql", "host", fallback="localhost")).strip() or "localhost"
    mysql_port = _parse_int(_pick_env("MYSQL_PORT", parser.get("mysql", "port", fallback="3306")), 3306)
    mysql_user = _pick_env("MYSQL_USER", parser.get("mysql", "user", fallback="root")).strip() or "root"

    password_env = parser.get("mysql", "password_env", fallback="MYSQL_PASSWORD").strip() or "MYSQL_PASSWORD"
    mysql_password = _pick_env(password_env, parser.get("mysql", "password", fallback=""))
    mysql_charset = _pick_env("MYSQL_CHARSET", parser.get("mysql", "charset", fallback="utf8mb4")).strip() or "utf8mb4"
    stock_db = parser.get("mysql", "stock_db", fallback="stock_data").strip() or "stock_data"
    index_db = parser.get("mysql", "index_db", fallback="index_data").strip() or "index_data"
    ths_index_db = _pick_env(
        "THS_INDEX_DB",
        parser.get("mysql", "ths_index_db", fallback="ths_index_daily"),
    ).strip() or "ths_index_daily"
    ths_index_member_db = _pick_env(
        "THS_INDEX_MEMBER_DB",
        parser.get("mysql", "ths_index_member_db", fallback="ths_index_member"),
    ).strip() or "ths_index_member"
    mysql_driver = _pick_env("MYSQL_DRIVER", parser.get("mysql", "driver", fallback="pymysql")).strip() or "pymysql"

    mysql = MysqlConfig(
        host=mysql_host,
        port=mysql_port,
        user=mysql_user,
        password=mysql_password,
        charset=mysql_charset,
        stock_db=stock_db,
        index_db=index_db,
        ths_index_db=ths_index_db,
        ths_index_member_db=ths_index_member_db,
        driver=mysql_driver,
    )

    # --- tushare ---
    token_cfg = parser.get("tushare", "token", fallback="").strip()
    token_env = parser.get("tushare", "token_env", fallback="TUSHARE_TOKEN").strip() or "TUSHARE_TOKEN"
    token_env_alt = parser.get("tushare", "token_env_alt", fallback="TS_TOKEN").strip() or "TS_TOKEN"
    token = os.environ.get(token_env) or os.environ.get(token_env_alt) or token_cfg

    exchange = _pick_env("TUSHARE_EXCHANGE", parser.get("tushare", "exchange", fallback="")).strip()
    cal_start = _pick_env("TRADE_CAL_START", parser.get("tushare", "trade_cal_start", fallback="")).strip() or start_time
    cal_end = _pick_env("TRADE_CAL_END", parser.get("tushare", "trade_cal_end", fallback="")).strip() or end_time

    tushare = TushareConfig(
        token=token,
        exchange=exchange,
        trade_cal_start=cal_start,
        trade_cal_end=cal_end,
    )

    # --- ai ---
    ai_provider = _pick_env("AI_PROVIDER", parser.get("ai", "provider", fallback="qwen")).strip() or "qwen"
    provider_norm = ai_provider.lower()
    default_key_env = "OPENAI_API_KEY" if provider_norm in {"openai", "codex"} else "QWEN_API_KEY"
    default_model = "gpt-4o-mini" if provider_norm in {"openai", "codex"} else "qwen-plus"
    default_base_url = (
        "https://api.openai.com/v1"
        if provider_norm in {"openai", "codex"}
        else "https://dashscope.aliyuncs.com/compatible-mode/v1"
    )

    ai_key_env = parser.get("ai", "api_key_env", fallback=default_key_env).strip() or default_key_env
    ai_key = _pick_env(ai_key_env, parser.get("ai", "api_key", fallback="")).strip()
    ai_model = _pick_env("AI_MODEL", parser.get("ai", "model", fallback=default_model)).strip() or default_model
    ai_base_url = _pick_env(
        "AI_BASE_URL",
        parser.get("ai", "base_url", fallback=default_base_url),
    ).strip() or default_base_url
    ai_temperature = _parse_float(
        _pick_env("AI_TEMPERATURE", parser.get("ai", "temperature", fallback="0.2")),
        0.2,
    )
    ai_max_tokens = _parse_int(
        _pick_env("AI_MAX_TOKENS", parser.get("ai", "max_tokens", fallback="2500")),
        2500,
    )
    ai_timeout = _parse_int(
        _pick_env("AI_TIMEOUT_SEC", parser.get("ai", "timeout_sec", fallback="120")),
        120,
    )
    ai_max_iters = _parse_int(
        _pick_env("AI_MAX_ITERS", parser.get("ai", "max_iters", fallback="5")),
        5,
    )
    ai_candidates_per_iter = _parse_int(
        _pick_env("AI_CANDIDATES_PER_ITER", parser.get("ai", "candidates_per_iter", fallback="1")),
        1,
    )
    ai_candidates_per_iter = max(1, ai_candidates_per_iter)
    ai_candidate_gen_workers = _parse_int(
        _pick_env("AI_CANDIDATE_GEN_WORKERS", parser.get("ai", "candidate_gen_workers", fallback="0")),
        0,
    )
    ai_candidate_gen_workers = max(0, ai_candidate_gen_workers)
    ai_output_dir = _pick_env("AI_OUTPUT_DIR", parser.get("ai", "output_dir", fallback="ai/output/ai_runs")).strip()
    if not ai_output_dir:
        ai_output_dir = "ai/output/ai_runs"
    ai_promote = _parse_bool(
        _pick_env("AI_PROMOTE_ON_SUCCESS", parser.get("ai", "promote_on_success", fallback="0")),
        False,
    )
    ai_static_validate = _parse_bool(
        _pick_env("AI_STATIC_VALIDATE", parser.get("ai", "static_validate", fallback="1")),
        True,
    )
    ai_min_trades = _parse_int(
        _pick_env("AI_MIN_TRADES", parser.get("ai", "min_trades", fallback="1")),
        1,
    )
    ai_min_trades = max(ai_min_trades, 0)
    ai_min_num_days = _parse_int(
        _pick_env("AI_MIN_NUM_DAYS", parser.get("ai", "min_num_days", fallback="2")),
        2,
    )
    ai_min_num_days = max(ai_min_num_days, 0)

    ai = AIConfig(
        provider=ai_provider,
        api_key=ai_key,
        model=ai_model,
        base_url=ai_base_url,
        temperature=ai_temperature,
        max_tokens=ai_max_tokens,
        timeout_sec=ai_timeout,
        max_iters=ai_max_iters,
        candidates_per_iter=ai_candidates_per_iter,
        candidate_gen_workers=ai_candidate_gen_workers,
        output_dir=ai_output_dir,
        promote_on_success=ai_promote,
        static_validate=ai_static_validate,
        min_trades=ai_min_trades,
        min_num_days=ai_min_num_days,
    )

    # --- transaction_cost ---
    tc_enable = _parse_bool(
        _pick_env("TC_ENABLE", parser.get("transaction_cost", "enable", fallback="0")),
        False,
    )
    tc_commission = _parse_float(
        _pick_env("TC_COMMISSION_RATE", parser.get("transaction_cost", "commission_rate", fallback="0.0003")),
        0.0003,
    )
    tc_min_commission = _parse_float(
        _pick_env("TC_MIN_COMMISSION", parser.get("transaction_cost", "min_commission", fallback="5")),
        5.0,
    )
    tc_stamp = _parse_float(
        _pick_env("TC_STAMP_DUTY_RATE", parser.get("transaction_cost", "stamp_duty_rate", fallback="0.001")),
        0.001,
    )
    tc_slippage = _parse_float(
        _pick_env("TC_SLIPPAGE_BPS", parser.get("transaction_cost", "slippage_bps", fallback="5")),
        5.0,
    )
    tc_buy_comm = _parse_bool(
        _pick_env("TC_INCLUDE_BUY_COMMISSION", parser.get("transaction_cost", "include_buy_commission", fallback="1")),
        True,
    )
    tc_sell_comm = _parse_bool(
        _pick_env("TC_INCLUDE_SELL_COMMISSION", parser.get("transaction_cost", "include_sell_commission", fallback="1")),
        True,
    )

    transaction_cost = TransactionCostConfig(
        enable=tc_enable,
        commission_rate=tc_commission,
        min_commission=tc_min_commission,
        stamp_duty_rate=tc_stamp,
        slippage_bps=tc_slippage,
        include_buy_commission=tc_buy_comm,
        include_sell_commission=tc_sell_comm,
    )

    # --- portfolio ---
    engine = _pick_env("PORTFOLIO_ENGINE", parser.get("portfolio", "engine", fallback="legacy")).strip().lower()
    if not engine:
        engine = "legacy"
    initial_capital = _parse_float(
        _pick_env("PORTFOLIO_INITIAL_CAPITAL", parser.get("portfolio", "initial_capital", fallback="1000000")),
        1000000.0,
    )
    position_size_method = _pick_env(
        "PORTFOLIO_POSITION_SIZE_METHOD",
        parser.get("portfolio", "position_size_method", fallback="equal"),
    ).strip().lower() or "equal"
    max_positions = _parse_int(
        _pick_env("PORTFOLIO_MAX_POSITIONS", parser.get("portfolio", "max_positions", fallback="0")),
        0,
    )
    max_single_position_pct = _parse_float(
        _pick_env(
            "PORTFOLIO_MAX_SINGLE_POSITION_PCT",
            parser.get("portfolio", "max_single_position_pct", fallback="0.25"),
        ),
        0.25,
    )
    max_gross_exposure = _parse_float(
        _pick_env(
            "PORTFOLIO_MAX_GROSS_EXPOSURE",
            parser.get("portfolio", "max_gross_exposure", fallback="1.0"),
        ),
        1.0,
    )
    cash_buffer_pct = _parse_float(
        _pick_env("PORTFOLIO_CASH_BUFFER_PCT", parser.get("portfolio", "cash_buffer_pct", fallback="0.05")),
        0.05,
    )
    allow_partial_fill = _parse_bool(
        _pick_env("PORTFOLIO_ALLOW_PARTIAL_FILL", parser.get("portfolio", "allow_partial_fill", fallback="1")),
        True,
    )
    lot_size = _parse_int(
        _pick_env("PORTFOLIO_LOT_SIZE", parser.get("portfolio", "lot_size", fallback="100")),
        100,
    )

    portfolio = PortfolioConfig(
        engine=engine,
        initial_capital=initial_capital,
        position_size_method=position_size_method,
        max_positions=max_positions,
        max_single_position_pct=max_single_position_pct,
        max_gross_exposure=max_gross_exposure,
        cash_buffer_pct=cash_buffer_pct,
        allow_partial_fill=allow_partial_fill,
        lot_size=lot_size,
    )

    # --- trade constraints ---
    tc_enable_no_trade = _parse_bool(
        _pick_env("TC_NO_TRADE_DAY", parser.get("trade_constraints", "enable_no_trade_day", fallback="1")),
        True,
    )
    tc_enable_limit = _parse_bool(
        _pick_env("TC_LIMIT_ENABLE", parser.get("trade_constraints", "enable_limit", fallback="1")),
        True,
    )
    tc_limit_up = _parse_float(
        _pick_env("TC_LIMIT_UP_PCT", parser.get("trade_constraints", "limit_up_pct", fallback="0.098")),
        0.098,
    )
    tc_limit_down = _parse_float(
        _pick_env("TC_LIMIT_DOWN_PCT", parser.get("trade_constraints", "limit_down_pct", fallback="0.098")),
        0.098,
    )
    tc_enable_volume = _parse_bool(
        _pick_env("TC_VOLUME_LIMIT", parser.get("trade_constraints", "enable_volume_limit", fallback="0")),
        False,
    )
    tc_participation = _parse_float(
        _pick_env("TC_MAX_PARTICIPATION", parser.get("trade_constraints", "max_participation_rate", fallback="0.05")),
        0.05,
    )
    tc_require_next_bar = _parse_bool(
        _pick_env("TC_REQUIRE_NEXT_BAR", parser.get("trade_constraints", "require_next_bar", fallback="1")),
        True,
    )

    trade_constraints = TradeConstraintConfig(
        enable_no_trade_day=tc_enable_no_trade,
        enable_limit=tc_enable_limit,
        limit_up_pct=tc_limit_up,
        limit_down_pct=tc_limit_down,
        enable_volume_limit=tc_enable_volume,
        max_participation_rate=tc_participation,
        require_next_bar=tc_require_next_bar,
    )

    return AppConfig(
        paths=paths,
        backtest=backtest,
        run=run,
        joblib=joblib_cfg,
        performance=perf,
        strategy=strategy,
        mysql=mysql,
        tushare=tushare,
        ai=ai,
        transaction_cost=transaction_cost,
        portfolio=portfolio,
        trade_constraints=trade_constraints,
    )


def get_config(*, reload: bool = False) -> AppConfig:
    global _CONFIG_CACHE
    if reload or _CONFIG_CACHE is None:
        _CONFIG_CACHE = load_config()
    return _CONFIG_CACHE
