# app/utils/interval.py
# -*- coding: utf-8 -*-
"""号码重复出现间隔天数统计。

对每个红球/蓝球号码，统计其在历史开奖中相邻两次出现之间的天数间隔
（基于 draw_date），并汇总出：
  - 平均间隔天数
  - 最短 / 最长间隔天数
  - 当前连续未出现的间隔天数（距最近一次出现）

输入：按 issue 升序的历史行（dict 列表，含 draw_date / red1..red6 / blue）。
输出：
  - red_interval:  {num: {"avg": x, "min": x, "max": x, "cur_missing_days": x, "times": n}}
  - blue_interval: {num: {...}}
  仅包含出现过至少 2 次的号码（至少 1 个间隔）。
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Iterable

RED_COLS = [f"red{i}" for i in range(1, 7)]


def _parse_date(s: Any) -> date | None:
    if not s:
        return None
    s = str(s).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def compute_interval_stats(rows: list[dict[str, Any]]) -> dict[str, dict[int, dict[str, float]]]:
    """计算红球/蓝球各号码的重复出现间隔天数。

    rows 须按时间升序（issue ASC）排列；每期 dict 含 draw_date 与 red1..red6、blue。
    返回 {"red": {num: stat}, "blue": {num: stat}}。
    stat 字段：
      avg              平均相邻出现间隔天数（float）
      min / max        最短 / 最长相邻出现间隔天数（int）
      cur_missing_days 距最近一次出现的间隔天数（int）
      times            该号码出现总次数（int）
    未出现或仅出现 1 次的号码不会出现在结果中（无法计算间隔）。
    """
    # 按号码收集出现日期序列
    red_dates: dict[int, list[date]] = {}
    blue_dates: dict[int, list[date]] = {}
    red_times: dict[int, int] = {}
    blue_times: dict[int, int] = {}

    for r in rows:
        d = _parse_date(r.get("draw_date"))
        for c in RED_COLS:
            v = r.get(c)
            if v is None:
                continue
            red_times[v] = red_times.get(v, 0) + 1
            if d is not None:
                red_dates.setdefault(v, []).append(d)
        b = r.get("blue")
        if b is not None:
            blue_times[b] = blue_times.get(b, 0) + 1
            if d is not None:
                blue_dates.setdefault(b, []).append(d)

    def _agg(dates_by_num: dict[int, list[date]],
              times_by_num: dict[int, int],
              last_date: date | None) -> dict[int, dict[str, float]]:
        out: dict[int, dict[str, float]] = {}
        for num, dates in dates_by_num.items():
            if len(dates) < 2:
                continue
            gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
            gaps_pos = [g for g in gaps if g >= 0]
            if not gaps_pos:
                continue
            out[num] = {
                "avg": round(sum(gaps_pos) / len(gaps_pos), 1),
                "min": min(gaps_pos),
                "max": max(gaps_pos),
                "cur_missing_days": (last_date - dates[-1]).days if last_date else 0,
                "times": times_by_num.get(num, len(dates)),
            }
        return out

    last_red = max((d for ds in red_dates.values() for d in ds), default=None)
    last_blue = max((d for ds in blue_dates.values() for d in ds), default=None)

    return {
        "red": _agg(red_dates, red_times, last_red),
        "blue": _agg(blue_dates, blue_times, last_blue),
    }
