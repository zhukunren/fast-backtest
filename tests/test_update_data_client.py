from __future__ import annotations

import functools

import pandas as pd
import pytest

from tools import update_data_client as client


pytestmark = pytest.mark.unit


def _settings(
    tokens: tuple[str, ...] = ("token-a", "token-b"),
    *,
    retry_empty: bool = False,
    max_rows: int = 3,
    depth: int = 4,
) -> client.ClientSettings:
    return client.ClientSettings(
        tokens=tokens,
        per_token_concurrency=1,
        cooldown_seconds=60,
        retry_empty_response=retry_empty,
        max_rows=max_rows,
        range_max_depth=depth,
        log_calls=False,
    )


class _FakePro:
    def __init__(self, token: str) -> None:
        self.token = token
        self.daily_calls = 0

    def daily(self, **kwargs):
        self.daily_calls += 1
        return pd.DataFrame({"trade_date": ["2024-01-02"], "close": [10.0]})

    def query(self, api_name: str, **kwargs):
        return pd.DataFrame({"trade_date": ["2024-01-03"], "api": [api_name]})


class _FakeTs:
    def __init__(self) -> None:
        self.pro_bar_calls = 0
        def pro_bar(**kwargs):
            self.pro_bar_calls += 1
            api = kwargs["api"]
            return pd.DataFrame({"trade_date": ["2024-01-04"], "close": [11.0], "token": [api.token]})

        self.pro_bar = pro_bar


def _runtime(settings: client.ClientSettings, logs: list[str] | None = None) -> client.ClientRuntime:
    logger = logs.append if logs is not None else (lambda _message: None)
    return client.ClientRuntime(
        settings_provider=lambda: settings,
        logger=logger,
        client_factory=_FakePro,
        redact_error=lambda error, *, token="": str(error).replace(str(token), "<redacted>"),
    )


def test_runtime_dispatches_string_partial_query_and_pro_bar(monkeypatch) -> None:
    fake_ts = _FakeTs()
    runtime = client.ClientRuntime(
        settings_provider=lambda: _settings(("token-a",)),
        logger=lambda _message: None,
        client_factory=_FakePro,
        redact_error=lambda error, *, token="": str(error),
        ts_module=fake_ts,
    )
    monkeypatch.setattr(client.time, "sleep", lambda _seconds: None)

    daily = runtime.call("daily", ts_code="000001.SZ")
    queried = runtime.call(
        functools.partial(lambda **kwargs: None, api_name="daily"),
        ts_code="000001.SZ",
    )
    pro_bar = runtime.call(fake_ts.pro_bar, ts_code="000001.SZ")

    assert daily["close"].tolist() == [10.0]
    assert queried["api"].tolist() == ["daily"]
    assert pro_bar["token"].tolist() == ["token-a"]
    assert fake_ts.pro_bar_calls == 1


def test_runtime_retries_empty_response_and_redacts_token(monkeypatch) -> None:
    settings = _settings(("secret-token",), retry_empty=True)
    logs: list[str] = []
    runtime = _runtime(settings, logs)
    pool = runtime.ensure_pool()
    calls = 0

    def flaky(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return pd.DataFrame()
        raise RuntimeError("failed secret-token request")

    pool.pros[0].flaky = flaky
    monkeypatch.setattr(client.time, "sleep", lambda _seconds: None)

    result = runtime.call("flaky")

    assert result.empty
    assert calls == 4
    assert all("secret-token" not in message for message in logs)


def test_runtime_splits_large_date_ranges_and_merges_frames(monkeypatch) -> None:
    runtime = _runtime(_settings(("token-a",), max_rows=3, depth=3))
    monkeypatch.setattr(client.time, "sleep", lambda _seconds: None)
    calls: list[tuple[str, str]] = []

    def fetch(**kwargs):
        start = kwargs["start_date"]
        end = kwargs["end_date"]
        calls.append((start, end))
        if start == end:
            return pd.DataFrame({"trade_date": [start], "close": [1.0]})
        return pd.DataFrame({"trade_date": [start, end, "2024-01-02"], "close": [1.0, 2.0, 1.5]})

    runtime.ensure_pool().pros[0].fetch = fetch
    result = runtime.call_range("fetch", "20240101", "20240104", max_rows=3)

    assert len(calls) > 1
    assert result["trade_date"].is_monotonic_increasing
    assert result["trade_date"].is_unique


def test_runtime_rejects_missing_tokens() -> None:
    runtime = _runtime(_settings(()))

    with pytest.raises(RuntimeError, match="TuShare token"):
        runtime.ensure_pool()
