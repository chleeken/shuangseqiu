# app/analyzer.py
# -*- coding: utf-8 -*-
"""历史开奖统计分析（统计下推 SQLite，零第三方依赖）。

各维度统计结果统一为 list[dict]：
  red_freq    [{"num", "count", "rate"}]   1~33 全量，rate=count/total
  blue_freq   [{"blue", "count", "rate"}]   1~16 全量
  red_missing [{"num", "missing"}]          遗漏期数，按 missing 降序
  blue_missing[{"blue", "missing"}]
  sum_dist    [{"sum_bucket", "count"}]     5 个和值桶
  odd_even    [{"odd", "count", "ratio"}]    按 odd 升序
  zone_ratio  [{"z1","z2","z3","count","ratio"}] 按 count 降序
  consecutive [{"consecutive", "count"}]
  repeat_last [{"repeat", "count"}]
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any, Iterable

from app.db.history_db import HistoryDB


RED_COLS = [f"red{i}" for i in range(1, 7)]
SUM_BUCKETS = ["60以下", "60-89", "90-119", "120-149", "150及以上"]


@dataclass
class AnalysisResult:
    window: int
    total: int
    red_freq: list[dict]
    blue_freq: list[dict]
    red_missing: list[dict]
    blue_missing: list[dict]
    sum_dist: list[dict]
    odd_even: list[dict]
    zone_ratio: list[dict]
    consecutive: list[dict]
    repeat_last: list[dict]
    summary: dict[str, Any]


class Analyzer:
    def __init__(self, db: HistoryDB):
        self.db = db

    # ---------- 数据读取（按期号升序；window 为 0/None 表示全部） ----------
    def load_rows(self, window: int | None = None) -> list[dict]:
        sql = "SELECT * FROM draws ORDER BY issue ASC"
        if window and window > 0:
            sql = (
                "SELECT * FROM (SELECT * FROM draws ORDER BY issue DESC "
                f"LIMIT {int(window)}) ORDER BY issue ASC"
            )
        conn = sqlite3.connect(self.db.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in conn.execute(sql).fetchall()]
        finally:
            conn.close()

    def analyze(self, window: int | None = 50) -> AnalysisResult:
        rows = self.load_rows(window)
        total = len(rows)
        if total == 0:
            raise RuntimeError("本地没有开奖数据，请先下载或手动录入。")

        # 各期派生量一次性算好，后续统计复用
        for r in rows:
            reds = [r[c] for c in RED_COLS]
            r["sum"] = sum(reds)
            r["odd"] = sum(n % 2 for n in reds)
            r["z1"] = sum(1 for n in reds if 1 <= n <= 11)
            r["z2"] = sum(1 for n in reds if 12 <= n <= 22)
            r["z3"] = sum(1 for n in reds if 23 <= n <= 33)
            s = sorted(reds)
            r["consec"] = sum(1 for a, b in zip(s, s[1:]) if b - a == 1)
        # 与上一期重号（第一期记 0）
        prev: set[int] = set()
        for r in rows:
            cur = set(r[c] for c in RED_COLS)
            r["repeat"] = len(cur & prev)
            prev = cur

        red_freq = self._red_freq(rows, total)
        blue_freq = self._blue_freq(rows, total)
        red_missing = self._red_missing(rows, total)
        blue_missing = self._blue_missing(rows, total)
        sum_dist = self._sum_dist(rows)
        odd_even = self._odd_even(rows)
        zone_ratio = self._zone_ratio(rows)
        consecutive = self._dist_stat([r["consec"] for r in rows], "consecutive")
        repeat_last = self._dist_stat([r["repeat"] for r in rows], "repeat")

        red_by_count = sorted(red_freq, key=lambda x: x["count"], reverse=True)
        blue_by_count = sorted(blue_freq, key=lambda x: x["count"], reverse=True)

        summary = {
            "window": window or 0,
            "total": total,
            "latest_issue": rows[-1]["issue"],
            "latest_date": rows[-1]["draw_date"],
            "red_hot": [r["num"] for r in red_by_count[:6]],
            "red_cold": [r["num"] for r in red_missing[:6]],
            "blue_hot": [r["blue"] for r in blue_by_count[:3]],
            "blue_cold": [r["blue"] for r in blue_missing[:3]],
            "avg_sum": round(sum(r["sum"] for r in rows) / total, 2),
        }

        return AnalysisResult(
            window=window or 0, total=total,
            red_freq=red_freq, blue_freq=blue_freq,
            red_missing=red_missing, blue_missing=blue_missing,
            sum_dist=sum_dist, odd_even=odd_even,
            zone_ratio=zone_ratio, consecutive=consecutive,
            repeat_last=repeat_last, summary=summary,
        )

    # ---------- 各维度统计 ----------
    @staticmethod
    def _red_freq(rows: list[dict], total: int) -> list[dict]:
        counts = {n: 0 for n in range(1, 34)}
        for r in rows:
            for c in RED_COLS:
                counts[r[c]] += 1
        return [
            {"num": n, "count": counts[n],
             "rate": round(counts[n] / total, 4) if total else 0.0}
            for n in range(1, 34)
        ]

    @staticmethod
    def _blue_freq(rows: list[dict], total: int) -> list[dict]:
        counts = {b: 0 for b in range(1, 17)}
        for r in rows:
            counts[r["blue"]] += 1
        return [
            {"blue": b, "count": counts[b],
             "rate": round(counts[b] / total, 4) if total else 0.0}
            for b in range(1, 17)
        ]

    @staticmethod
    def _red_missing(rows: list[dict], total: int) -> list[dict]:
        """遗漏期数：以窗口内最后一期（index total-1）为基准；未出现过记 total。"""
        last_pos: dict[int, int] = {}
        for i, r in enumerate(rows):
            for c in RED_COLS:
                last_pos[r[c]] = i
        out = [
            {"num": n, "missing": total - 1 - last_pos.get(n, -1)}
            for n in range(1, 34)
        ]
        out.sort(key=lambda x: x["missing"], reverse=True)
        return out

    @staticmethod
    def _blue_missing(rows: list[dict], total: int) -> list[dict]:
        last_pos: dict[int, int] = {}
        for i, r in enumerate(rows):
            last_pos[r["blue"]] = i
        out = [
            {"blue": b, "missing": total - 1 - last_pos.get(b, -1)}
            for b in range(1, 17)
        ]
        out.sort(key=lambda x: x["missing"], reverse=True)
        return out

    @staticmethod
    def _sum_dist(rows: list[dict]) -> list[dict]:
        bucket = {label: 0 for label in SUM_BUCKETS}
        for r in rows:
            s = r["sum"]
            label = ("60以下" if s < 60 else "60-89" if s < 90
                     else "90-119" if s < 120 else "120-149"
                     if s < 150 else "150及以上")
            bucket[label] += 1
        return [{"sum_bucket": lab, "count": bucket[lab]}
                for lab in SUM_BUCKETS]

    @staticmethod
    def _odd_even(rows: list[dict]) -> list[dict]:
        out = []
        for odd in range(7):  # 奇数个 0~6
            count = sum(1 for r in rows if r["odd"] == odd)
            if count:
                out.append({"odd": odd, "count": count,
                            "ratio": f"{odd}:{6 - odd}"})
        return out

    @staticmethod
    def _zone_ratio(rows: list[dict]) -> list[dict]:
        groups: dict[tuple, int] = {}
        for r in rows:
            key = (r["z1"], r["z2"], r["z3"])
            groups[key] = groups.get(key, 0) + 1
        out = [
            {"z1": z1, "z2": z2, "z3": z3, "count": cnt,
             "ratio": f"{z1}:{z2}:{z3}"}
            for (z1, z2, z3), cnt in groups.items()
        ]
        out.sort(key=lambda x: x["count"], reverse=True)
        return out

    @staticmethod
    def _dist_stat(values: Iterable[int], key: str) -> list[dict]:
        """0~5 分布统计（连号对数 / 与上期重号数）。"""
        counts: dict[int, int] = {}
        for v in values:
            counts[v] = counts.get(v, 0) + 1
        return [{key: k, "count": c} for k, c in sorted(counts.items())]
