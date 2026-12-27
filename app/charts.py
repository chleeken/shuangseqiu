# app/charts.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import (
    FigureCanvasTkAgg, NavigationToolbar2Tk,
)

from config import FONT_FAMILY

plt.rcParams["font.sans-serif"] = [FONT_FAMILY, "Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False


class ChartPanel:
    """图表容器：在指定 Tk 父容器中创建/重绘图表。"""

    def __init__(self, parent):
        self.parent = parent
        self.figure = plt.Figure(figsize=(8, 5), dpi=100)
        self.canvas = FigureCanvasTkAgg(self.figure, master=parent)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.toolbar = NavigationToolbar2Tk(self.canvas, parent)
        self.toolbar.update()

    def _clear(self):
        self.figure.clear()

    def draw_red_freq(self, red_freq):
        self._clear()
        ax = self.figure.add_subplot(111)
        nums = red_freq["num"].to_list()
        counts = red_freq["count"].to_list()
        ax.bar(nums, counts, color="#d12f43")
        ax.set_title("红球出现次数（统计窗口内）")
        ax.set_xlabel("红球号码")
        ax.set_ylabel("出现次数")
        ax.set_xticks(nums)
        ax.tick_params(labelsize=8)
        self.figure.tight_layout()
        self.canvas.draw()

    def draw_blue_freq(self, blue_freq):
        self._clear()
        ax = self.figure.add_subplot(111)
        nums = blue_freq["blue"].to_list()
        counts = blue_freq["count"].to_list()
        ax.bar(nums, counts, color="#1f6feb")
        ax.set_title("蓝球出现次数（统计窗口内）")
        ax.set_xlabel("蓝球号码")
        ax.set_ylabel("出现次数")
        ax.set_xticks(nums)
        ax.tick_params(labelsize=8)
        self.figure.tight_layout()
        self.canvas.draw()

    def draw_red_missing(self, red_missing):
        self._clear()
        ax = self.figure.add_subplot(111)
        nums = red_missing["num"].to_list()
        missing = red_missing["missing"].to_list()
        ax.bar(nums, missing, color="#9a6700")
        ax.set_title("红球当前遗漏期数")
        ax.set_xlabel("红球号码")
        ax.set_ylabel("遗漏期数")
        ax.set_xticks(nums)
        ax.tick_params(labelsize=8)
        self.figure.tight_layout()
        self.canvas.draw()

    def draw_sum_hist(self, sum_dist):
        self._clear()
        ax = self.figure.add_subplot(111)
        labels = sum_dist["sum_bucket"].to_list()
        counts = sum_dist["count"].to_list()
        ax.bar(labels, counts, color="#1a7f37")
        ax.set_title("红球和值分布")
        ax.set_ylabel("期数")
        self.figure.tight_layout()
        self.canvas.draw()

    def draw_odd_even_pie(self, odd_even):
        self._clear()
        ax = self.figure.add_subplot(111)
        labels = odd_even["ratio"].to_list()
        sizes = odd_even["count"].to_list()
        ax.pie(sizes, labels=[f"{l}（{s}期）" for l, s in zip(labels, sizes)],
               autopct="%1.1f%%", startangle=90)
        ax.set_title("红球奇偶比分布")
        self.figure.tight_layout()
        self.canvas.draw()

    def draw_zone_ratio(self, zone_ratio):
        """绘制三区比分布条形图。"""
        self._clear()
        ax = self.figure.add_subplot(111)
        labels = zone_ratio["ratio"].to_list()
        counts = zone_ratio["count"].to_list()
        ax.bar(labels, counts, color="#2e7d32")
        ax.set_title("红球三区比分布（1-11 / 12-22 / 23-33）")
        ax.set_xlabel("三区比")
        ax.set_ylabel("出现期数")
        ax.tick_params(labelsize=9)
        self.figure.tight_layout()
        self.canvas.draw()
