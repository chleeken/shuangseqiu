# app/charts.py
# -*- coding: utf-8 -*-
"""纯 Tkinter Canvas 手绘图表（无 matplotlib 依赖）。

提供 6 种图表类型，接口与开发报告原 matplotlib 版保持一致：
  - 红球频率柱状图（33 根柱）
  - 蓝球频率柱状图（16 根柱）
  - 红球遗漏柱状图（33 根柱）
  - 和值分布水平条形图（5 个分桶）
  - 奇偶比饼图
  - 三区比水平条形图

每个 draw_* 方法接收 Polars DataFrame（或 list[dict]），内部用 to_list 提取列。
窗口 resize 时自动重绘。
"""
from __future__ import annotations

import math
import tkinter as tk
from typing import Any


# ---------- 颜色常量 ----------
BAR_RED = "#d12f43"
BAR_BLUE = "#1f6feb"
BAR_ORANGE = "#9a6700"
BAR_GREEN = "#1a7f37"
BAR_ZONE = "#2e7d32"
PIE_COLORS = [
    "#e74c3c", "#3498db", "#2ecc71", "#f39c12",
    "#9b59b6", "#1abc9c", "#e67e22", "#34495e",
]
BG = "#ffffff"
GRID = "#dddddd"
LABEL = "#333333"


class ChartPanel(tk.Frame):
    """纯 Tkinter 图表容器：在父 Frame 内创建 Canvas，按需重绘。

    保持与原 matplotlib ChartPanel 相同的 6 个 draw_* 方法名与签名，
    因此 main_window.py 仅 import 名不变、无需改调用代码。
    """

    def __init__(self, parent: tk.Misc):
        super().__init__(parent, background=BG)
        self.canvas = tk.Canvas(self, background=BG, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self._last_draw: tuple | None = None
        self.canvas.bind("<Configure>", self._on_resize)

    def _on_resize(self, _event) -> None:
        """窗口 resize 时重绘最后一次绘制的图。"""
        if self._last_draw:
            kind, data = self._last_draw
            if kind == "bar":
                self._draw_bar(*data)
            elif kind == "pie":
                self._draw_pie(*data)
            elif kind == "hbar":
                self._draw_hbar(*data)

    # ---------- 公共绘制入口（与原 matplotlib 版同名同签名） ----------
    def draw_red_freq(self, red_freq) -> None:
        """红球频率柱状图：33 根柱，x=号码，y=出现次数。"""
        nums = self._col(red_freq, "num")
        counts = self._col(red_freq, "count")
        self._draw_bar(nums, counts, "红球出现次数（统计窗口内）",
                       BAR_RED, "红球号码", "出现次数")

    def draw_blue_freq(self, blue_freq) -> None:
        """蓝球频率柱状图：16 根柱。"""
        nums = self._col(blue_freq, "blue")
        counts = self._col(blue_freq, "count")
        self._draw_bar(nums, counts, "蓝球出现次数（统计窗口内）",
                       BAR_BLUE, "蓝球号码", "出现次数")

    def draw_red_missing(self, red_missing) -> None:
        """红球遗漏柱状图：x=号码（升序），y=遗漏期数。"""
        rows = self._rows_sorted_by_num(red_missing)
        nums = [r["num"] for r in rows]
        missing = [r["missing"] for r in rows]
        self._draw_bar(nums, missing, "红球当前遗漏期数",
                       BAR_ORANGE, "红球号码", "遗漏期数")

    def draw_sum_hist(self, sum_dist) -> None:
        """和值分布水平条形图：5 个分桶。"""
        labels = self._col(sum_dist, "sum_bucket")
        counts = self._col(sum_dist, "count")
        order = ["60以下", "60-89", "90-119", "120-149", "150及以上"]
        idx = {v: i for i, v in enumerate(order)}
        pairs = sorted(zip(labels, counts), key=lambda p: idx.get(p[0], 99))
        self._draw_hbar([p[0] for p in pairs], [p[1] for p in pairs],
                        "红球和值分布", BAR_GREEN, "期数")

    def draw_odd_even_pie(self, odd_even) -> None:
        """奇偶比饼图。"""
        labels = self._col(odd_even, "ratio")
        counts = self._col(odd_even, "count")
        self._draw_pie(labels, counts, "红球奇偶比分布")

    def draw_zone_ratio(self, zone_ratio) -> None:
        """三区比水平条形图。"""
        labels = self._col(zone_ratio, "ratio")
        counts = self._col(zone_ratio, "count")
        self._draw_hbar(labels, counts, "红球三区比分布（1-11 / 12-22 / 23-33）",
                        BAR_ZONE, "出现期数")

    # ---------- 内部：数据提取 ----------
    @staticmethod
    def _col(df: Any, col_name: str) -> list:
        """从 Polars DataFrame 或 list[dict] 提取一列。

        Polars DataFrame 没有顶层 to_list（那是 Series 的方法），
        故用 isinstance 判断 + df[col_name].to_list()；list[dict] 走列表推导。
        """
        if hasattr(df, "select") and hasattr(df, "height"):
            # Polars DataFrame
            return df[col_name].to_list()
        return [r[col_name] for r in df]

    @staticmethod
    def _rows_sorted_by_num(df: Any) -> list[dict]:
        if hasattr(df, "iter_rows"):
            rows = list(df.iter_rows(named=True))
        else:
            rows = df
        return sorted(rows, key=lambda r: r["num"])

    # ---------- 内部：绘制实现 ----------
    def _draw_bar(self, nums, values, title, color, x_label, y_label):
        c = self.canvas
        c.delete("all")
        w = max(c.winfo_width(), 400)
        h = max(c.winfo_height(), 280)
        ml, mr, mt, mb = 52, 20, 34, 58
        plot_w = w - ml - mr
        plot_h = h - mt - mb
        # 关键：先记录本次绘制参数（即使画布尚未布局完成、暂不能画），
        # 让后续 <Configure> 触发 _on_resize 时能重绘，
        # 否则"图表显示"按钮点完切到图表页、canvas 从 1x1 布局开时，
        # 因 _last_draw 为 None 导致图表永远空白。
        self._last_draw = ("bar", (nums, values, title, color, x_label, y_label))
        if plot_w <= 0 or plot_h <= 0 or not nums:
            return

        max_v = max(values) or 1
        n = len(nums)
        bar_w = max(4, int(plot_w * 0.7 / n))
        gap = (plot_w - n * bar_w) // max(n, 1)
        start_x = ml + gap // 2

        # 网格线（5 条）+ y 轴刻度
        grid_lines = 4
        for i in range(grid_lines + 1):
            y = mt + int(plot_h * i / grid_lines)
            c.create_line(ml, y, ml + plot_w, y, fill=GRID)
            val = int(max_v * (1 - i / grid_lines))
            c.create_text(ml - 8, y, text=str(val), fill=LABEL,
                         anchor="e", font=("Consolas", 10))

        # 柱子
        for i, (num, v) in enumerate(zip(nums, values)):
            x0 = start_x + i * (bar_w + gap)
            bar_h = int(plot_h * v / max_v)
            x1 = x0 + bar_w
            y0 = mt + plot_h - bar_h
            y1 = mt + plot_h
            c.create_rectangle(x0, y0, x1, y1, fill=color, outline="")
            # x 轴标签：33 个时隔 2 显示避免拥挤
            if n <= 16 or i % 2 == 0:
                lbl = f"{num:02d}" if isinstance(num, int) else str(num)
                c.create_text((x0 + x1) // 2, y1 + 10, text=lbl,
                              fill=LABEL, font=("Consolas", 9))

        # 标题 + 轴标签
        c.create_text(w // 2, 16, text=title, fill=LABEL,
                      font=("宋体", 13, "bold"))
        c.create_text(ml + plot_w // 2, h - 8, text=x_label,
                      fill=LABEL, font=("宋体", 10))
        c.create_text(14, mt + plot_h // 2, text=y_label,
                      fill=LABEL, font=("宋体", 10), anchor="s")

    def _draw_hbar(self, labels, values, title, color, y_label):
        c = self.canvas
        c.delete("all")
        w = max(c.winfo_width(), 400)
        h = max(c.winfo_height(), 280)
        ml, mr, mt, mb = 90, 40, 34, 34
        plot_w = w - ml - mr
        plot_h = h - mt - mb
        # 先记录参数再判尺寸，保证 <Configure> 能重绘（见 _draw_bar 注释）
        self._last_draw = ("hbar", (labels, values, title, color, y_label))
        if plot_w <= 0 or plot_h <= 0 or not labels:
            return

        n = len(labels)
        max_v = max(values) or 1
        bar_h = max(14, int(plot_h * 0.7 / n))
        gap = (plot_h - n * bar_h) // max(n, 1)
        start_y = mt + gap // 2

        # 网格线（垂直 5 条）+ x 轴刻度
        for i in range(5):
            x = ml + int(plot_w * i / 4)
            c.create_line(x, mt, x, mt + plot_h, fill=GRID)
            val = int(max_v * i / 4)
            c.create_text(x, mt + plot_h + 18, text=str(val),
                          fill=LABEL, font=("Consolas", 10), anchor="n")

        # 横条
        for i, (lab, v) in enumerate(zip(labels, values)):
            y0 = start_y + i * (bar_h + gap)
            bar_w = int(plot_w * v / max_v)
            y1 = y0 + bar_h
            c.create_rectangle(ml, y0, ml + bar_w, y1, fill=color, outline="")
            c.create_text(ml - 8, (y0 + y1) // 2, text=lab,
                          fill=LABEL, anchor="e", font=("宋体", 11))
            c.create_text(ml + bar_w + 8, (y0 + y1) // 2, text=str(v),
                          fill=LABEL, anchor="w", font=("Consolas", 11))

        c.create_text(w // 2, 16, text=title, fill=LABEL,
                      font=("宋体", 13, "bold"))
        c.create_text(ml + plot_w // 2, h - 8, text=y_label,
                      fill=LABEL, font=("宋体", 10))

    def _draw_pie(self, labels, values, title):
        c = self.canvas
        c.delete("all")
        w = max(c.winfo_width(), 400)
        h = max(c.winfo_height(), 280)
        if not values or sum(values) == 0:
            c.create_text(w // 2, h // 2, text="无数据", fill=LABEL,
                          font=("宋体", 12))
            return
        # 先记录参数再判尺寸，保证 <Configure> 能重绘（见 _draw_bar 注释）
        self._last_draw = ("pie", (labels, values, title))

        total = sum(values)
        pie_cx = int(w * 0.30)
        pie_cy = int(h * 0.55)
        radius = max(30, min(w, h) // 5)

        start_angle = -90  # 从顶部开始（顺时针）
        for i, (lab, v) in enumerate(zip(labels, values)):
            frac = v / total
            sweep = int(frac * 360)
            if sweep == 0:
                continue
            color = PIE_COLORS[i % len(PIE_COLORS)]
            # 逆时针绘制
            c.create_arc(
                pie_cx - radius, pie_cy - radius,
                pie_cx + radius, pie_cy + radius,
                start=start_angle, extent=-sweep,
                fill=color, outline="white",
            )
            # 扇形百分比标签（中心 60% 半径处）
            mid = start_angle - sweep / 2
            rad = math.radians(mid)
            tx = pie_cx + int(radius * 0.6 * math.cos(rad))
            ty = pie_cy + int(radius * 0.6 * math.sin(rad))
            c.create_text(tx, ty, text=f"{frac * 100:.1f}%",
                          fill="white", font=("Consolas", 10, "bold"))
            start_angle -= sweep

        # 图例（右侧）
        legend_x = int(w * 0.62)
        legend_y = int(h * 0.20)
        c.create_text(w // 2, 16, text=title, fill=LABEL,
                      font=("宋体", 13, "bold"))
        for i, (lab, v) in enumerate(zip(labels, values)):
            color = PIE_COLORS[i % len(PIE_COLORS)]
            y = legend_y + i * 24
            c.create_rectangle(legend_x, y, legend_x + 16, y + 16,
                              fill=color, outline="")
            c.create_text(legend_x + 24, y + 8,
                          text=f"{lab}（{v}期，{v / total * 100:.1f}%）",
                          fill=LABEL, anchor="w", font=("宋体", 11))
