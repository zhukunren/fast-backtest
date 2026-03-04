"""
Strategy-related Flask route handlers.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd
from flask import jsonify


@dataclass
class WebStrategyRoutesRuntime:
    feature_manager: object
    feature_type: object
    user_role_enum: object
    get_call_limiter: object
    get_user_output_root: object
    safe_strategy_name: object
    build_strategy_generator: object
    validate_strategy_code_security: object
    web_logger: object
    user_last_strategy: dict[str, dict[str, str]]
    config_lock: object
    with_user_output_env: object
    get_config: object
    normalize_date: object
    sanitize_symbol_code: object
    normalize_percent_target: object
    parse_json_from_text: object
    build_llm_client: object


def generate_strategy_handler(*, user_id: str, user_role, data: dict, runtime: WebStrategyRoutesRuntime):
    limiter = runtime.get_call_limiter()
    request_text = str(data.get("strategy_request") or data.get("request") or "").strip()
    raw_strategy_name = str(data.get("strategy_name") or data.get("strategyName") or "ai_strategy").strip()
    strategy_name = runtime.safe_strategy_name(raw_strategy_name)

    if not request_text:
        return jsonify({"ok": False, "error": "strategy_request_required"}), 400

    if not runtime.feature_manager.has_feature(user_role, runtime.feature_type.AI_BASIC_GENERATION):
        return jsonify({"ok": False, "error": "权限不足"}), 403

    allowed, error_msg = limiter.check_and_increment(user_id, runtime.feature_type.AI_BASIC_GENERATION)
    if not allowed:
        return jsonify({"ok": False, "error": error_msg}), 429

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    user_root = runtime.get_user_output_root(user_id)
    session_dir = user_root / "ai_runs" / f"{timestamp}_{strategy_name}"
    stage = "init"

    try:
        session_dir.mkdir(parents=True, exist_ok=True)
        stage = "generate"
        generator = runtime.build_strategy_generator()
        code = generator.generate(request_text, constraints=[], iteration=1)

        stage = "security_check"
        runtime.validate_strategy_code_security(code, source="generated_strategy")

        stage = "compile"
        compile(code, "<strategy>", "exec")

        stage = "save"
        strategy_path = session_dir / f"{strategy_name}.py"
        strategy_path.write_text(code, encoding="utf-8")
        (session_dir / "request.txt").write_text(request_text, encoding="utf-8")

        runtime.user_last_strategy[user_id] = {
            "strategy_request": request_text,
            "strategy_path": str(strategy_path),
            "generated_at": datetime.now().isoformat(),
        }

        return jsonify(
            {
                "ok": True,
                "review_ok": True,
                "review": {"ok": True, "confidence": 0, "summary": "", "reasons": []},
                "output_file": str(strategy_path),
            }
        )
    except Exception as exc:
        runtime.web_logger.exception("generate failed: user_id=%s stage=%s", user_id, stage)
        try:
            session_dir.mkdir(parents=True, exist_ok=True)
            (session_dir / "error.txt").write_text(f"stage: {stage}\nerror: {exc}\n", encoding="utf-8")
        except Exception:
            pass
        return jsonify({"ok": False, "error": "generate_failed", "detail": {"stage": stage}}), 500


def stock_kline_handler(
    *,
    user_id: str,
    stock_code: str,
    query_args: Mapping[str, object],
    runtime: WebStrategyRoutesRuntime,
):
    try:
        symbol_code = runtime.sanitize_symbol_code(stock_code)
    except ValueError:
        return jsonify({"ok": False, "error": "symbol_code_invalid"}), 400

    qs = query_args or {}
    start_time = runtime.normalize_date(qs.get("start", ""))
    end_time = runtime.normalize_date(qs.get("end", ""))
    try:
        limit = int(qs.get("limit", 500))
    except Exception:
        limit = 500
    limit = max(0, min(5000, limit))

    df = None
    with runtime.config_lock:
        with runtime.with_user_output_env(user_id):
            cfg = runtime.get_config()
            path = Path(cfg.paths.stock_data) / f"{symbol_code}_data.csv"
            if path.exists():
                df = pd.read_csv(path)

    if df is None:
        try:
            from data import read_daily_from_mysql

            df = read_daily_from_mysql(
                symbol_code,
                start_date=start_time or None,
                end_date=end_time or None,
                columns=["trade_date", "open", "high", "low", "close", "vol"],
            )
            if "vol" in df.columns and "volume" not in df.columns:
                df = df.rename(columns={"vol": "volume"})
        except Exception:
            runtime.web_logger.exception("kline query failed: user_id=%s symbol=%s", user_id, symbol_code)
            return jsonify({"ok": False, "error": "kline_query_failed"}), 500

    df = df.copy()
    if "trade_date" in df.columns:
        df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce")
        df = df.dropna(subset=["trade_date"])
        if start_time:
            df = df[df["trade_date"] >= pd.to_datetime(start_time)]
        if end_time:
            df = df[df["trade_date"] <= pd.to_datetime(end_time)]
        df = df.sort_values("trade_date", kind="mergesort")
        df["trade_date"] = df["trade_date"].dt.strftime("%Y-%m-%d")

    if "direction" not in df.columns:
        df["direction"] = ""

    cols = ["trade_date", "open", "high", "low", "close", "volume", "direction"]
    for col in cols:
        if col not in df.columns:
            df[col] = None

    if limit > 0:
        df = df.tail(limit)

    return jsonify(
        {
            "ok": True,
            "stock_code": symbol_code,
            "rows": df[cols].to_dict(orient="records"),
        }
    )


def optimize_handler(*, user_id: str, user_role, data: dict, runtime: WebStrategyRoutesRuntime):
    if user_role not in (runtime.user_role_enum.VIP, runtime.user_role_enum.ADMIN):
        return jsonify({"ok": False, "error": "权限不足"}), 403

    limiter = runtime.get_call_limiter()
    allowed, error_msg = limiter.check_and_increment(user_id, runtime.feature_type.AI_ITERATION)
    if not allowed:
        return jsonify({"ok": False, "error": error_msg}), 429

    current_request = str(data.get("current_strategy_request") or data.get("strategy_request") or "").strip()
    if not current_request:
        return jsonify({"ok": False, "error": "strategy_request_required"}), 400

    goal = str(data.get("goal") or "").strip()
    target_value = data.get("target_value")
    metrics = data.get("current_metrics") or data.get("metrics") or {}
    if not isinstance(metrics, dict):
        metrics = {}
    if "cum_return" not in metrics and "total_return" in metrics:
        metrics["cum_return"] = metrics.get("total_return")

    target_desc = ""
    if goal:
        if goal.upper() in {"MAX_RETURN", "MAX_TOTAL_RETURN"}:
            target_desc = (
                "目标: 提高累计收益率"
                f"(>= {(runtime.normalize_percent_target(target_value, allow_percent=True) * 100):.2f}%)"
            )
        elif goal.upper() in {"MIN_DRAWDOWN", "MIN_MAX_DRAWDOWN"}:
            target_desc = (
                "目标: 降低最大回撤"
                f"(<= {(runtime.normalize_percent_target(target_value, allow_percent=True) * 100):.2f}%)"
            )
        elif goal.upper() in {"MAX_SHARPE", "MAX_SHARPE_RATIO"}:
            target_desc = f"目标: 提高夏普比率(>= {float(target_value or 0):.2f})"
        elif goal.upper() in {"HIGH_WIN_RATE", "MAX_WIN_RATE"}:
            target_desc = (
                "目标: 提高胜率"
                f"(>= {(runtime.normalize_percent_target(target_value, allow_percent=True) * 100):.2f}%)"
            )

    metrics_lines = []
    for key in ["cum_return", "max_drawdown", "sharpe_ratio", "win_rate", "trade_cnt", "stock_cnt"]:
        if key in metrics:
            metrics_lines.append(f"{key}: {metrics.get(key)}")
    metrics_text = "; ".join(metrics_lines) if metrics_lines else "无"

    prompt_lines = [
        "你是量化策略提示词优化助手。",
        "根据当前策略描述与回测指标，生成更好的策略描述。",
        "要求：",
        "- 输出严格JSON对象，包含 new_strategy_request 和 reasoning。",
        "- new_strategy_request 用中文，简洁明确，<=200字，不含代码块/Markdown。",
        "- new_strategy_request 可包含1-3行，用于指导AI生成策略。",
        "- reasoning 用一句话说明调整原因。",
        f"{target_desc}" if target_desc else "目标: 提升策略表现",
        f"当前指标: {metrics_text}",
        "当前策略描述:",
        current_request,
    ]
    prompt = "\n".join([line for line in prompt_lines if line])

    try:
        client = runtime.build_llm_client()
        cfg = runtime.get_config()
        response = client.chat(
            messages=[
                {"role": "system", "content": "只输出JSON，不要额外文字。"},
                {"role": "user", "content": prompt},
            ],
            temperature=max(0.1, min(0.7, cfg.ai.temperature)),
            max_tokens=min(1200, max(400, cfg.ai.max_tokens)),
        )
    except Exception:
        runtime.web_logger.exception("optimize failed: user_id=%s", user_id)
        return jsonify({"ok": False, "error": "optimize_failed"}), 500

    parsed = runtime.parse_json_from_text(response)
    if not parsed:
        return jsonify({"ok": False, "error": "optimize_parse_failed"}), 500

    new_request = str(parsed.get("new_strategy_request") or "").strip()
    reasoning = str(parsed.get("reasoning") or "").strip()
    if not new_request:
        return jsonify({"ok": False, "error": "optimize_empty_strategy_request"}), 500

    return jsonify({"ok": True, "new_strategy_request": new_request, "reasoning": reasoning})


__all__ = [
    "WebStrategyRoutesRuntime",
    "generate_strategy_handler",
    "optimize_handler",
    "stock_kline_handler",
]
