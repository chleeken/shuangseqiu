# app/generator.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

import polars as pl

from config import GENERATE_GROUP_COUNT, RED_MAX, RED_MIN, BLUE_MAX, BLUE_MIN


@dataclass
class GenerateParams:
    strategy: str = "mixed"
    window: int = 50
    group_count: int = GENERATE_GROUP_COUNT  # 固定 10
    seed: int | None = None
    sum_min: int = 70
    sum_max: int = 130
    allowed_odd_even: list[str] = field(default_factory=lambda: ["3:3", "4:2", "2:4"])
    allowed_zone: list[str] = field(default_factory=list)  # 空表示不限
    max_consecutive: int = 2
    max_repeat_last: int = 2
    alpha: float = 0.4
    beta: float = 0.4
    gamma: float = 0.2


class NumberGenerator:
    def __init__(self, analysis: Any, latest_reds: list[int] | None = None):
        """analysis 为 Analyzer.analyze() 的结果。"""
        self.analysis = analysis
        self.latest_reds = latest_reds or []

    def _red_weights(self) -> dict[int, float]:
        freq = self.analysis.red_freq
        miss = self.analysis.red_missing
        freq_map = {r["num"]: r["count"] for r in freq.iter_rows(named=True)}
        miss_map = {r["num"]: r["missing"] for r in miss.iter_rows(named=True)}

        max_freq = max(freq_map.values()) or 1
        max_miss = max(miss_map.values()) or 1
        a, b, g = 0.4, 0.4, 0.2
        weights = {}
        for n in range(RED_MIN, RED_MAX + 1):
            f = freq_map.get(n, 0) / max_freq
            m = miss_map.get(n, 0) / max_miss
            weights[n] = a * f + b * m + g
        return weights

    def _blue_weights(self) -> dict[int, float]:
        freq = self.analysis.blue_freq
        miss = self.analysis.blue_missing
        freq_map = {r["blue"]: r["count"] for r in freq.iter_rows(named=True)}
        miss_map = {r["blue"]: r["missing"] for r in miss.iter_rows(named=True)}
        max_freq = max(freq_map.values()) or 1
        max_miss = max(miss_map.values()) or 1
        return {
            n: 0.4 * freq_map.get(n, 0) / max_freq
               + 0.4 * miss_map.get(n, 0) / max_miss
               + 0.2
            for n in range(BLUE_MIN, BLUE_MAX + 1)
        }

    @staticmethod
    def _weighted_sample(weights: dict[int, float], k: int,
                         rng: random.Random) -> list[int]:
        """不放回加权抽样 k 个。"""
        nums = list(weights.keys())
        w = [max(weights[n], 1e-6) for n in nums]
        chosen: list[int] = []
        for _ in range(k):
            total = sum(w)
            r = rng.random() * total
            acc = 0.0
            for i, n in enumerate(nums):
                acc += w[i]
                if r <= acc:
                    chosen.append(n)
                    nums.pop(i)
                    w.pop(i)
                    break
        return sorted(chosen)

    def _pass_filter(self, reds: list[int]) -> tuple[bool, dict[str, Any]]:
        red_sum = sum(reds)
        odd = sum(n % 2 for n in reds)
        odd_even = f"{odd}:{6 - odd}"
        z1 = sum(1 for n in reds if 1 <= n <= 11)
        z2 = sum(1 for n in reds if 12 <= n <= 22)
        z3 = sum(1 for n in reds if 23 <= n <= 33)
        zone = f"{z1}:{z2}:{z3}"
        consecutive = sum(
            1 for a, b in zip(reds, reds[1:]) if b - a == 1
        )
        repeat = len(set(reds) & set(self.latest_reds))

        ok = True
        if not (self.params.sum_min <= red_sum <= self.params.sum_max):
            ok = False
        if self.params.allowed_odd_even and odd_even not in self.params.allowed_odd_even:
            ok = False
        if self.params.allowed_zone and zone not in self.params.allowed_zone:
            ok = False
        if consecutive > self.params.max_consecutive:
            ok = False
        if repeat > self.params.max_repeat_last:
            ok = False

        metrics = {
            "red_sum": red_sum, "odd_count": odd, "odd_even": odd_even,
            "zone_ratio": zone, "consecutive": consecutive,
            "repeat_last": repeat,
        }
        return ok, metrics

    def generate(self, params: GenerateParams) -> list[dict[str, Any]]:
        self.params = params
        rng = random.Random(params.seed)
        red_w = self._red_weights()
        blue_w = self._blue_weights()

        groups: list[dict[str, Any]] = []
        seen: set[tuple] = set()
        attempts = 0
        max_attempts = 5000

        while len(groups) < params.group_count and attempts < max_attempts:
            attempts += 1
            if params.strategy == "random":
                reds = sorted(rng.sample(range(RED_MIN, RED_MAX + 1), 6))
            else:
                reds = self._weighted_sample(red_w, 6, rng)
            blue = self._weighted_sample(blue_w, 1, rng)[0]

            ok, metrics = self._pass_filter(reds)
            key = (tuple(reds), blue)
            if not ok or key in seen:
                continue

            seen.add(key)
            groups.append({
                "reds": reds,
                "blue": blue,
                **metrics,
            })

        if len(groups) < params.group_count:
            raise RuntimeError(
                f"仅生成 {len(groups)} 组满足条件的号码，"
                f"已尝试 {attempts} 次；请放宽过滤条件后重试。"
            )
        return groups
