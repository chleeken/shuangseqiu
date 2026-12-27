# app/analyzer.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any

import polars as pl

from app.db.history_db import HistoryDB


RED_COLS = [f"red{i}" for i in range(1, 7)]


@dataclass
class AnalysisResult:
    window: int
    total: int
    red_freq: pl.DataFrame
    blue_freq: pl.DataFrame
    red_missing: pl.DataFrame
    blue_missing: pl.DataFrame
    sum_dist: pl.DataFrame
    odd_even: pl.DataFrame
    zone_ratio: pl.DataFrame
    consecutive: pl.DataFrame
    repeat_last: pl.DataFrame
    summary: dict[str, Any]


class Analyzer:
    def __init__(self, db: HistoryDB):
        self.db = db

    def load_df(self, window: int | None = None) -> pl.DataFrame:
        """按期号升序读取；window 为 None 或 0 表示全部。"""
        sql = "SELECT * FROM draws ORDER BY issue ASC"
        if window and window > 0:
            sql = (
                "SELECT * FROM (SELECT * FROM draws ORDER BY issue DESC "
                f"LIMIT {int(window)}) ORDER BY issue ASC"
            )
        with sqlite3.connect(self.db.db_path) as conn:
            rows = conn.execute(sql).fetchall()
            cols = [d[0] for d in conn.execute("SELECT * FROM draws LIMIT 1").description]
        if not rows:
            return pl.DataFrame(schema={c: pl.Utf8 for c in cols})
        return pl.DataFrame([dict(zip(cols, r)) for r in rows])

    def analyze(self, window: int | None = 50) -> AnalysisResult:
        df = self.load_df(window)
        total = df.height
        if total == 0:
            raise RuntimeError("本地没有开奖数据，请先下载或手动录入。")

        # ---- 红球频率（长表） ----
        red_long = df.select(RED_COLS).unpivot(value_name="num")
        red_freq = (
            red_long.group_by("num")
            .agg(pl.len().alias("count"))
            .with_columns((pl.col("count") / total).round(4).alias("rate"))
            .sort("count", descending=True)
        )
        # 补齐 1~33 中未出现的号码
        red_freq = pl.DataFrame({"num": list(range(1, 34))}).join(
            red_freq, on="num", how="left"
        ).with_columns(
            pl.col("count").fill_null(0),
            pl.col("rate").fill_null(0.0),
        ).sort("num")

        # ---- 蓝球频率 ----
        blue_freq = (
            df.group_by("blue")
            .agg(pl.len().alias("count"))
            .with_columns((pl.col("count") / total).round(4).alias("rate"))
            .sort("blue")
        )
        blue_freq = pl.DataFrame({"blue": list(range(1, 17))}).join(
            blue_freq, on="blue", how="left"
        ).with_columns(
            pl.col("count").fill_null(0),
            pl.col("rate").fill_null(0.0),
        ).sort("blue")

        # ---- 遗漏值：以窗口内最后一期为基准 ----
        df_idx = df.with_row_index("pos")
        red_long_idx = df_idx.select("pos", *RED_COLS).unpivot(
            index="pos", value_name="num"
        )
        red_last = red_long_idx.group_by("num").agg(
            pl.col("pos").max().alias("last_pos")
        )
        max_pos = df_idx["pos"].max()
        red_missing = (
            pl.DataFrame({"num": list(range(1, 34))})
            .join(red_last, on="num", how="left")
            .with_columns(
                pl.when(pl.col("last_pos").is_null())
                .then(pl.lit(total))
                .otherwise(pl.lit(max_pos) - pl.col("last_pos"))
                .alias("missing")
            )
            .sort("missing", descending=True)
        )

        blue_last = df_idx.select("pos", "blue").group_by("blue").agg(
            pl.col("pos").max().alias("last_pos")
        )
        blue_missing = (
            pl.DataFrame({"blue": list(range(1, 17))})
            .join(blue_last, on="blue", how="left")
            .with_columns(
                pl.when(pl.col("last_pos").is_null())
                .then(pl.lit(total))
                .otherwise(pl.lit(max_pos) - pl.col("last_pos"))
                .alias("missing")
            )
            .sort("missing", descending=True)
        )

        # ---- 和值分布 ----
        sum_df = df.with_columns(
            (pl.sum_horizontal(RED_COLS)).alias("red_sum")
        )
        sum_dist = (
            sum_df.group_by(
                pl.when(pl.col("red_sum") < 60).then(pl.lit("60以下"))
                .when(pl.col("red_sum") < 90).then(pl.lit("60-89"))
                .when(pl.col("red_sum") < 120).then(pl.lit("90-119"))
                .when(pl.col("red_sum") < 150).then(pl.lit("120-149"))
                .otherwise(pl.lit("150及以上"))
                .alias("sum_bucket")
            )
            .agg(pl.len().alias("count"))
            .sort("sum_bucket")
        )

        # ---- 奇偶比 ----
        odd_even = df.with_columns(
            pl.sum_horizontal([(pl.col(c) % 2 == 1).cast(pl.Int32)
                              for c in RED_COLS]).alias("odd")
        ).group_by("odd").agg(pl.len().alias("count")).sort("odd")
        odd_even = odd_even.with_columns(
            (pl.concat_str([pl.col("odd"), pl.lit(":"),
                            pl.lit(6) - pl.col("odd")])).alias("ratio")
        )

        # ---- 三区比 ----
        zone_exprs = []
        for lo, hi, name in ((1, 11, "z1"), (12, 22, "z2"), (23, 33, "z3")):
            zone_exprs.append(
                pl.sum_horizontal([
                    ((pl.col(c) >= lo) & (pl.col(c) <= hi)).cast(pl.Int32)
                    for c in RED_COLS
                ]).alias(name)
            )
        zone_ratio = (
            df.with_columns(zone_exprs)
            .group_by(["z1", "z2", "z3"])
            .agg(pl.len().alias("count"))
            .sort("count", descending=True)
        )
        zone_ratio = zone_ratio.with_columns(
            pl.concat_str([pl.col("z1"), pl.lit(":"),
                          pl.col("z2"), pl.lit(":"),
                          pl.col("z3")]).alias("ratio")
        )

        # ---- 连号组数（相邻对数量） ----
        consecutive = self._consecutive_dist(df)

        # ---- 与上一期重号 ----
        repeat_last = self._repeat_last_dist(df)

        summary = {
            "window": window or 0,
            "total": total,
            "latest_issue": df["issue"].tail(1).item(),
            "latest_date": df["draw_date"].tail(1).item(),
            "red_hot": red_freq.sort("count", descending=True).head(6)["num"].to_list(),
            "red_cold": red_missing.head(6)["num"].to_list(),
            "blue_hot": blue_freq.sort("count", descending=True).head(3)["blue"].to_list(),
            "blue_cold": blue_missing.head(3)["blue"].to_list(),
            "avg_sum": round(sum_df["red_sum"].mean(), 2),
        }

        return AnalysisResult(
            window=window or 0, total=total,
            red_freq=red_freq, blue_freq=blue_freq,
            red_missing=red_missing, blue_missing=blue_missing,
            sum_dist=sum_dist, odd_even=odd_even,
            zone_ratio=zone_ratio, consecutive=consecutive,
            repeat_last=repeat_last, summary=summary,
        )

    @staticmethod
    def _consecutive_dist(df: pl.DataFrame) -> pl.DataFrame:
        """计算每期红球相邻对数量（0~5）。"""
        counts = []
        for row in df.select(RED_COLS).iter_rows():
            nums = sorted(row)
            pairs = sum(1 for a, b in zip(nums, nums[1:]) if b - a == 1)
            counts.append(pairs)
        return (
            pl.DataFrame({"consecutive": counts})
            .group_by("consecutive").agg(pl.len().alias("count"))
            .sort("consecutive")
        )

    @staticmethod
    def _repeat_last_dist(df: pl.DataFrame) -> pl.DataFrame:
        """计算每期与上一期红球的重复个数（第一期记为 0）。"""
        repeats = [0]
        rows = df.select(RED_COLS).to_numpy().tolist()
        for i in range(1, len(rows)):
            repeats.append(len(set(rows[i]) & set(rows[i - 1])))
        return (
            pl.DataFrame({"repeat": repeats})
            .group_by("repeat").agg(pl.len().alias("count"))
            .sort("repeat")
        )
