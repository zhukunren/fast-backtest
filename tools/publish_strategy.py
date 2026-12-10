"""Validate and publish a local strategy package, then optionally run and monitor it remotely."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools._support.strategies.strategy_publish_client import (
    PublishError,
    StrategyPublishClient,
    WaitTimeout,
    normalize_server_url,
    positive_seconds,
    task_failed,
    validate_task_id,
)
from tools._support.strategies.strategy_publish_package import PackageError, build_strategy_upload


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="本地策略打包发布与服务器回测查询。")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--strategy-dir", type=Path, help="包含源码、config.ini、strategy_description.json 的目录。")
    target.add_argument("--task-id", help="查询已提交的服务器回测任务。")
    parser.add_argument(
        "--server", default=os.environ.get("BACKTEST_SERVER_URL", ""), help="服务地址；默认 BACKTEST_SERVER_URL。"
    )
    parser.add_argument("--token-env", default="WEB_ADMIN_TOKEN", help="读取管理令牌的环境变量名。")
    parser.add_argument("--name", help="服务器策略标识；默认本地目录名。")
    parser.add_argument("--overwrite", action="store_true", help="显式覆盖同名策略；服务器先归档旧目录。")
    parser.add_argument("--backtest", action="store_true", help="上传成功后提交服务器回测。")
    parser.add_argument("--wait", action="store_true", help="等待任务结束；可与 --backtest 或 --task-id 一起使用。")
    parser.add_argument("--dry-run", action="store_true", help="离线校验并预览打包，不要求令牌、不请求服务器。")
    parser.add_argument("--request-timeout", type=positive_seconds, default=60, help="单次请求超时秒数，默认 60。")
    parser.add_argument("--wait-timeout", type=positive_seconds, default=1800, help="等待任务的最长秒数，默认 1800。")
    parser.add_argument("--poll-interval", type=positive_seconds, default=2, help="任务查询间隔秒数，默认 2。")
    parser.add_argument(
        "--allow-http", action="store_true", help="显式允许受信任内网/VPN 的 HTTP；默认仅 HTTPS 或本机 HTTP。"
    )
    parser.add_argument("--json-out", type=Path, help="将不含令牌的发布/查询结果另存为 JSON。")
    return parser


def _validate_options(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.task_id and (args.name or args.overwrite or args.backtest or args.dry_run):
        parser.error("--task-id 不能与 --name/--overwrite/--backtest/--dry-run 一起使用。")
    if args.wait and args.strategy_dir and not args.backtest:
        parser.error("发布时 --wait 需要同时指定 --backtest。")
    if args.dry_run and args.wait:
        parser.error("--dry-run 不能与 --wait 一起使用。")
    if not args.server and not args.dry_run:
        parser.error("请设置 --server 或 BACKTEST_SERVER_URL。")


def _redact(value, token: str):
    if isinstance(value, str):
        return value.replace(token, "<redacted>") if token else value
    if isinstance(value, dict):
        return {_redact(key, token): _redact(item, token) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact(item, token) for item in value]
    return value


def _emit(result: dict[str, object], path: Path | None, token: str, *, print_output: bool = True) -> None:
    encoded = json.dumps(_redact(result, token), ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
        try:
            temporary.write_text(encoded, encoding="utf-8")
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    if print_output:
        print(encoded, end="")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _validate_options(parser, args)
    token = os.environ.get(args.token_env, "")
    result: dict[str, object] = {"ok": False, "operation": "status" if args.task_id else "publish", "stage": "validate"}
    client = None
    exit_code = 0
    try:
        server = normalize_server_url(args.server, allow_http=args.allow_http) if args.server else ""
        result["server"] = server
        package = build_strategy_upload(args.strategy_dir, name=args.name) if args.strategy_dir else None
        if package is not None:
            result.update(strategy_name=package.name, package=package.summary(), overwrite=args.overwrite)
            if server:
                result["strategy_url"] = server + "/strategies/" + package.name
        if args.dry_run:
            result.update(ok=True, status="validated", backtest_requested=args.backtest)
        else:
            if not token:
                raise PublishError(f"请设置管理令牌环境变量 {args.token_env}。")
            client = StrategyPublishClient(server, token, timeout=args.request_timeout, allow_http=args.allow_http)
            if package is not None:
                result["stage"] = "upload"
                result["upload"] = client.upload(package, overwrite=args.overwrite)
                result.update(ok=True, status="uploaded")
            if args.task_id:
                result.update(stage="status", task_id=validate_task_id(args.task_id))
                progress = client.task_status(args.task_id)
            elif args.backtest and package is not None:
                result.update(stage="submit_backtest", ok=False)
                progress = client.submit_backtest(package.name)
            else:
                progress = None
            if progress is not None:
                task_id = progress["task_id"]
                result.update(
                    task_id=task_id,
                    status_url=server + "/api/strategy-runs/" + task_id,
                    progress=progress,
                    status=progress["status"],
                    ok=not task_failed(progress),
                )
                if args.wait:
                    result["stage"] = "wait"
                    _emit(result, args.json_out, token, print_output=False)
                    print(_redact(f"任务已受理: {task_id}；等待服务器结果。", token), file=sys.stderr)
                    progress = client.wait(progress, timeout=args.wait_timeout, poll_interval=args.poll_interval)
                result.update(progress=progress, status=progress["status"], ok=not task_failed(progress))
                exit_code = 1 if task_failed(progress) else 0
    except WaitTimeout as exc:
        result.update(ok=False, status="wait_timeout", error=str(exc), progress=exc.progress)
        exit_code = 2
    except (PackageError, PublishError, OSError) as exc:
        result.update(ok=False, status="error", error=str(exc))
        exit_code = 1
    except KeyboardInterrupt:
        result.update(ok=False, status="interrupted", error="本地等待已中断；已提交的服务器任务继续运行。")
        exit_code = 130
    finally:
        if client is not None:
            client.close()
    try:
        _emit(result, args.json_out, token)
    except OSError as exc:
        result.update(ok=False, status="report_write_failed", error=f"无法写入 JSON 报告: {exc}")
        _emit(result, None, token)
        return 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
