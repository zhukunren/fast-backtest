"""Agent-side submission command, copied into the writable analysis directory."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4


def main() -> None:
    parser = argparse.ArgumentParser(description="提交当前策略的独立诊断回测")
    parser.add_argument("--start")
    parser.add_argument("--end")
    args = parser.parse_args()
    dates = {}
    for field, value in (("start_time", args.start), ("end_time", args.end)):
        if value:
            if datetime.strptime(value, "%Y%m%d").strftime("%Y%m%d") != value:
                parser.error("日期必须为 YYYYMMDD")
            dates[field] = value
    requests = Path.cwd() / "requests"
    requests.mkdir(exist_ok=True)
    identity = uuid4().hex
    temporary = requests / (identity + ".tmp")
    temporary.write_text(json.dumps(dates), encoding="utf-8")
    temporary.replace(temporary.with_suffix(".json"))
    print(
        json.dumps(
            {"request_id": identity, "yield_turn": True, "message": "请立即结束本回合，等待后端提供真实回测结果。"}
        )
    )


if __name__ == "__main__":
    main()
