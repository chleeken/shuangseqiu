# app/smart_picker.py
# -*- coding: utf-8 -*-
"""智能选号模块：多维度统计概率打分选号。

与 generator.py 的加权随机抽样不同，本模块：
  1. 从 6 大统计维度（红球频率/蓝球频率/红球遗漏/奇偶比/和值分布/三区比）
     计算每个候选号码与每个候选组合的"出现概率"；
  2. 叠加更多选号技术（连号约束、上期重号约束、奇偶平衡、号码间距/覆盖度）；
  3. 对候选组合整体打分 = 组合内各维度概率的加权几何/算术混合，
     取分数最高的一组；
  4. 去重迭代，选出用户设定的号组数量。

输入：Analyzer.analyze() 的结果（AnalysisResult）+ 最新一期红球。
输出：list[dict]，字段与 NumberGenerator.generate() 完全一致，
      可直接交给 GenerateDB.save_batch 落库、_render_result 渲染。
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

import polars as pl

from config import RED_MAX, RED_MIN, BLUE_MAX, BLUE_MIN
from app.analyzer import AnalysisResult


@dataclass
class SmartParams:
    """智能选号参数。"""
    window: int = 50
    group_count: int = 10
    seed: int | None = None
    # 和值范围（软约束：越界按比例降分而非直接淘汰）
    sum_min: int = 70
    sum_max: int = 130
    # 连号 / 上期重号 上限（软约束）
    max_consecutive: int = 2
    max_repeat_last: int = 2
    # 各维度权重（归一化后使用，缺省值即文档推荐配比）
    w_freq: float = 0.30      # 红球频率（热号）
    w_missing: float = 0.30   # 红球遗漏（冷号回补）
    w_blue_freq: float = 0.20 # 蓝球频率
    w_blue_missing: float = 0.10  # 蓝球遗漏（蓝球权重合计 0.30，与红球对齐）
    # 组合级修正权重
    w_sum: float = 0.25       # 和值落在统计分布密集桶内的加成
    w_odd_even: float = 0.25  # 奇偶比与历史分布贴合度
    w_zone: float = 0.25      # 三区比与历史分布贴合度
    w_consec: float = 0.10    # 连号越少分越高
    w_spread: float = 0.15    # 号码覆盖度（3 区都有则高）


class SmartPicker:
    """基于统计概率的智能选号器。"""

    def __init__(self, analysis: AnalysisResult,
                 latest_reds: list[int] | None = None,
                 exclude_combos: set[tuple] | None = None):
        """exclude_combos：需要排除的历史开奖组合集合。
        元素为 (红球元组升序, 蓝球)，与 (tuple(sorted(reds)), blue) 比对。
        传入后 pick() 会跳过与任一历史组合完全相同的候选。"""
        self.analysis = analysis
        self.latest_reds = set(latest_reds or [])
        self.exclude_combos = exclude_combos or set()
        self._precompute()

    # ---------- 预计算：把各维度 DataFrame 转成打分用字典 ----------
    def _precompute(self) -> None:
        a = self.analysis
        # 红球频率归一化（0~1）
        rf = {r["num"]: r["rate"] for r in a.red_freq.iter_rows(named=True)}
        self.red_freq = rf
        # 红球遗漏归一化（0~1，遗漏越大越冷）
        max_miss = max((r["missing"] for r in a.red_missing.iter_rows(named=True)), default=1) or 1
        self.red_miss = {r["num"]: r["missing"] / max_miss
                         for r in a.red_missing.iter_rows(named=True)}
        # 蓝球频率 / 遗漏
        bf = {r["blue"]: r["rate"] for r in a.blue_freq.iter_rows(named=True)}
        bmax = max((r["missing"] for r in a.blue_missing.iter_rows(named=True)), default=1) or 1
        self.blue_freq = bf
        self.blue_miss = {r["blue"]: r["missing"] / bmax
                          for r in a.blue_missing.iter_rows(named=True)}
        # 和值分布：桶 -> 占全部期数比例
        total = a.total or 1
        self.sum_dist = {r["sum_bucket"]: r["count"] / total
                         for r in a.sum_dist.iter_rows(named=True)}
        # 奇偶比分布：ratio("odd:even") -> 比例
        self.odd_even = {r["ratio"]: r["count"] / total
                         for r in a.odd_even.iter_rows(named=True)}
        # 三区比分布：ratio("z1:z2:z3") -> 比例
        self.zone = {r["ratio"]: r["count"] / total
                     for r in a.zone_ratio.iter_rows(named=True)}

    # ---------- 单号打分 ----------
    def _red_num_score(self, n: int, p: SmartParams) -> float:
        """红球单号综合分：频率(热) 与 遗漏(冷回补) 按权重混合。"""
        f = self.red_freq.get(n, 0.0)
        m = self.red_miss.get(n, 0.0)
        # w_freq 管热、w_missing 管冷回补，两者互补
        return p.w_freq * f + p.w_missing * m

    def _blue_num_score(self, n: int, p: SmartParams) -> float:
        f = self.blue_freq.get(n, 0.0)
        m = self.blue_miss.get(n, 0.0)
        return p.w_blue_freq * f + p.w_blue_missing * m

    # ---------- 组合级指标 ----------
    @staticmethod
    def _sum_bucket(red_sum: int) -> str:
        if red_sum < 60:
            return "60以下"
        if red_sum < 90:
            return "60-89"
        if red_sum < 120:
            return "90-119"
        if red_sum < 150:
            return "120-149"
        return "150及以上"

    @staticmethod
    def _odd_even_ratio(reds: list[int]) -> str:
        odd = sum(n % 2 for n in reds)
        return f"{odd}:{6 - odd}"

    @staticmethod
    def _zone_ratio_str(reds: list[int]) -> str:
        z1 = sum(1 for n in reds if 1 <= n <= 11)
        z2 = sum(1 for n in reds if 12 <= n <= 22)
        z3 = sum(1 for n in reds if 23 <= n <= 33)
        return f"{z1}:{z2}:{z3}"

    @staticmethod
    def _consecutive_count(reds: list[int]) -> int:
        s = sorted(reds)
        return sum(1 for a, b in zip(s, s[1:]) if b - a == 1)

    @staticmethod
    def _spread_score(reds: list[int]) -> float:
        """覆盖度：三区都有号=1.0，两区=0.6，单区=0.2。"""
        zones = {1 if n <= 11 else (2 if n <= 22 else 3) for n in reds}
        return {3: 1.0, 2: 0.6, 1: 0.2}.get(len(zones), 0.0)

    # ---------- 候选组合生成与打分 ----------
    def _candidate_reds(self, p: SmartParams, rng: random.Random,
                        n_candidates: int) -> list[list[int]]:
        """生成候选红球组合：按综合分取 Top 候选，再随机扰动保证多样性。

        策略：
          - 给 33 个红球算综合分，取分数最高的 12 个作为"主候选池"；
          - 每个组合从主池取 6 个（带随机性），并按概率接受部分冷号，
            避免每组都完全一样。
        """
        scores = {n: self._red_num_score(n, p) for n in range(RED_MIN, RED_MAX + 1)}
        ranked = sorted(scores, key=scores.get, reverse=True)
        pool = ranked[:12]  # 主候选池
        cand: list[list[int]] = []
        for _ in range(n_candidates):
            # 以 70% 概率从主池抽 6，30% 概率掺入 1~2 个池外冷号
            base = rng.sample(pool, 6)
            if rng.random() < 0.3:
                outsiders = [n for n in ranked[12:] if n not in base]
                if outsiders:
                    k = rng.choice([1, 2])
                    swap = rng.sample(outsiders, min(k, len(outsiders)))
                    remove = rng.sample(base, min(k, len(base)))
                    new = [x for x in base if x not in remove] + swap
                    base = sorted(new)[:6] if len(new) >= 6 else base
            cand.append(sorted(base))
        return cand

    def _combo_score(self, reds: list[int], blue: int, p: SmartParams) -> tuple[float, dict[str, Any]]:
        """对 (红球组合, 蓝球) 整体打分，返回 (分数, 指标字典)。"""
        red_sum = sum(reds)
        odd_even = self._odd_even_ratio(reds)
        zone = self._zone_ratio_str(reds)
        consec = self._consecutive_count(reds)
        repeat = len(set(reds) & self.latest_reds)
        spread = self._spread_score(reds)

        # 各维度概率（0~1）
        p_sum = self.sum_dist.get(self._sum_bucket(red_sum), 0.0)
        p_oe = self.odd_even.get(odd_even, 0.0)
        p_zone = self.zone.get(zone, 0.0)

        # 单号综合分平均（红球）+ 蓝球分
        red_avg = sum(self._red_num_score(n, p) for n in reds) / 6
        blue_score = self._blue_num_score(blue, p)

        # 软惩罚：和值越界 / 连号超上限 / 重号超上限 → 按超出比例扣分
        penalty = 1.0
        if red_sum < p.sum_min:
            penalty *= max(0.0, 1 - (p.sum_min - red_sum) / 40)
        elif red_sum > p.sum_max:
            penalty *= max(0.0, 1 - (red_sum - p.sum_max) / 40)
        if consec > p.max_consecutive:
            penalty *= 0.5
        if repeat > p.max_repeat_last:
            penalty *= 0.5

        # 总分：号码分(50%) + 蓝球分(15%) + 组合统计贴合度(35%)
        combo_stat = (p.w_sum * p_sum + p.w_odd_even * p_oe
                      + p.w_zone * p_zone + p.w_consec * (1 - consec / 5)
                      + p.w_spread * spread)
        combo_stat /= (p.w_sum + p.w_odd_even + p.w_zone
                       + p.w_consec + p.w_spread)  # 归一
        total = 0.50 * red_avg + 0.15 * blue_score + 0.35 * combo_stat
        total *= penalty

        metrics = {
            "red_sum": red_sum,
            "odd_count": sum(n % 2 for n in reds),
            "odd_even": odd_even,
            "zone_ratio": zone,
            "consecutive": consec,
            "repeat_last": repeat,
        }
        return total, metrics

    def pick(self, params: SmartParams) -> list[dict[str, Any]]:
        """选出 params.group_count 组，按得分降序返回。"""
        rng = random.Random(params.seed)
        # 候选数量 = 目标数 × 8，给去重和过滤留余量
        n_cand = max(params.group_count * 8, 40)

        # 1) 候选红球组合
        red_cands = self._candidate_reds(params, rng, n_cand)
        # 2) 候选蓝球（按蓝球分取 Top 5）
        blue_scores = {n: self._blue_num_score(n, params)
                       for n in range(BLUE_MIN, BLUE_MAX + 1)}
        top_blues = sorted(blue_scores, key=blue_scores.get, reverse=True)[:5]

        # 3) 笛卡尔组合打分，取分数最高的 group_count 组（去重 + 排除历史开奖）
        scored: list[tuple[float, list[int], int, dict]] = []
        seen: set[tuple] = set()
        for reds in red_cands:
            for blue in top_blues:
                key = (tuple(sorted(reds)), blue)
                if key in seen:
                    continue
                # 自动排除与历史开奖完全相同的组合
                if key in self.exclude_combos:
                    continue
                score, metrics = self._combo_score(reds, blue, params)
                scored.append((score, reds, blue, metrics))
                seen.add(key)

        scored.sort(key=lambda t: t[0], reverse=True)
        chosen = scored[:params.group_count]

        if len(chosen) < params.group_count:
            raise RuntimeError(
                f"智能选号仅产出 {len(chosen)} 组，"
                f"无法达到 {params.group_count} 组；请减少号组数量或放宽条件。"
            )

        results = []
        for score, reds, blue, metrics in chosen:
            results.append({
                "reds": sorted(reds),
                "blue": blue,
                **metrics,
                "score": round(score, 4),
            })
        return results
