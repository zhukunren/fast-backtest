from __future__ import annotations

from typing import Any


def compute_derived_metrics(
    nv_data: dict[str, Any] | None,
    trades_data: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not nv_data or "net_value" not in nv_data:
        return None

    dates = nv_data["dates"]
    nv_arr = nv_data["net_value"]
    dd_arr = nv_data.get("drawdown", [])

    result: dict[str, Any] = {}

    n_days = len(nv_arr)
    if n_days > 1:
        final_nv = nv_arr[-1]
        ann_factor = 250.0 / n_days
        ann_return = (final_nv ** ann_factor) - 1.0
        result["ann_return"] = round(ann_return, 6)

        daily_rets = []
        for i in range(1, len(nv_arr)):
            if nv_arr[i - 1] > 0:
                daily_rets.append(nv_arr[i] / nv_arr[i - 1] - 1.0)
        if daily_rets:
            import math

            mean_r = sum(daily_rets) / len(daily_rets)
            var_r = sum((r - mean_r) ** 2 for r in daily_rets) / len(daily_rets)
            std_r = math.sqrt(var_r) if var_r > 0 else 0.001
            sharpe = (mean_r / std_r) * math.sqrt(250) if std_r > 0 else 0.0
            result["sharpe"] = round(sharpe, 4)

        max_dd = min(dd_arr) if dd_arr else 0.0
        if max_dd < 0:
            result["calmar"] = round(ann_return / abs(max_dd), 4)
        else:
            result["calmar"] = None

        if dd_arr:
            max_dd_days = 0
            cur_dd_days = 0
            for drawdown in dd_arr:
                if drawdown < 0:
                    cur_dd_days += 1
                    max_dd_days = max(max_dd_days, cur_dd_days)
                else:
                    cur_dd_days = 0
            result["max_dd_days"] = max_dd_days

    if n_days > 20:
        monthly: dict[str, dict[str, float]] = {}
        prev_nv = nv_arr[0]
        prev_month = dates[0][:7]
        for i in range(1, len(dates)):
            cur_month = dates[i][:7]
            if cur_month != prev_month:
                year = prev_month[:4]
                month = prev_month[5:7]
                ret = (nv_arr[i - 1] / prev_nv - 1.0) if prev_nv > 0 else 0.0
                monthly.setdefault(year, {})[month] = round(ret, 6)
                prev_nv = nv_arr[i - 1]
                prev_month = cur_month
        year = prev_month[:4]
        month = prev_month[5:7]
        ret = (nv_arr[-1] / prev_nv - 1.0) if prev_nv > 0 else 0.0
        monthly.setdefault(year, {})[month] = round(ret, 6)
        result["monthly_returns"] = monthly

    if trades_data and "records" in trades_data:
        pnl_values = []
        for rec in trades_data["records"]:
            for key in ("盈亏", "pnl", "return_pct", "profit_loss"):
                if key in rec and rec[key] is not None:
                    try:
                        pnl_values.append(float(rec[key]))
                    except (TypeError, ValueError):
                        pass
                    break

        if pnl_values:
            edges = [-1e9, -0.10, -0.05, -0.02, 0.0, 0.02, 0.05, 0.10, 1e9]
            labels = ["<-10%", "-10~-5%", "-5~-2%", "-2~0%", "0~2%", "2~5%", "5~10%", ">10%"]
            counts = [0] * len(labels)
            for value in pnl_values:
                for idx in range(len(edges) - 1):
                    if edges[idx] <= value < edges[idx + 1]:
                        counts[idx] += 1
                        break
            result["pnl_distribution"] = {"labels": labels, "counts": counts}

            max_win_streak = max_loss_streak = 0
            cur_win = cur_loss = 0
            for value in pnl_values:
                if value > 0:
                    cur_win += 1
                    cur_loss = 0
                elif value < 0:
                    cur_loss += 1
                    cur_win = 0
                else:
                    cur_win = cur_loss = 0
                max_win_streak = max(max_win_streak, cur_win)
                max_loss_streak = max(max_loss_streak, cur_loss)
            result["max_win_streak"] = max_win_streak
            result["max_loss_streak"] = max_loss_streak

    return result
