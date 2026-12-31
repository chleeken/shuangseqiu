# app/ui/main_window.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import platform
import queue
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog
from pathlib import Path

from config import (
    FONT_UI, FONT_UI_BOLD, FONT_LOG, GENERATE_GROUP_COUNT,
    GENERATED_DIR, HISTORY_DB, DATA_DIR,
)
from app.db.history_db import HistoryDB
from app.db.generate_db import GenerateDB
from app.downloader import Downloader
from app.manual_input import ManualInputService
from app.analyzer import Analyzer
from app.generator import NumberGenerator, GenerateParams
from app.smart_picker import SmartPicker, SmartParams
from app.charts import ChartPanel
from app.exporter import Exporter
from app.utils.logger import LogBus
from app.utils.dialog import auto_close_tip, error_dialog
from app.utils.interval import compute_interval_stats


class MainWindow(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("双色球历史数据分析与号码生成工具 V1.0")
        self.geometry("1280x940")
        self.minsize(1080, 800)

        # 全局字体
        style = ttk.Style(self)
        style.configure("TButton", font=FONT_UI, padding=8)
        style.configure("TLabel", font=FONT_UI)
        style.configure("TEntry", font=FONT_UI)
        style.configure("Treeview", font=FONT_UI, rowheight=30)
        style.configure("Treeview.Heading", font=FONT_UI_BOLD)

        self.msg_queue: queue.Queue = queue.Queue()
        self.log_bus = LogBus(self.msg_queue)
        self.db = HistoryDB(HISTORY_DB)
        self.downloader = Downloader(self.db, self.log_bus.info)
        self.manual_service = ManualInputService(self.db, self.log_bus)
        self.analyzer = Analyzer(self.db)
        self._busy = False
        self._last_analysis = None
        self._last_groups = None
        self._last_gen_db_path = None

        self._build_topbar()
        self._build_body()
        self._build_log()
        self.after(120, self._poll_queue)
        self.log_bus.info("程序启动完成。数据目录：%s" % HISTORY_DB.parent)

    # ---------- 顶部按钮 ----------
    def _build_topbar(self):
        bar = ttk.Frame(self, padding=(10, 8))
        bar.pack(fill="x")
        buttons = [
            ("自动下载", self.on_download),
            ("手动录入", self.on_manual_input),
            ("数据分析", self.on_analyze),
            ("图表显示", self.on_chart),
            ("生成号码(10组)", self.on_generate),
            ("导出结果", self.on_export),
            ("打开生成目录", self.open_generated_dir),
        ]
        for text, cmd in buttons:
            ttk.Button(bar, text=text, command=cmd).pack(side="left", padx=6)

    # ---------- 左右分栏 ----------
    def _build_body(self):
        paned = ttk.Panedwindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=10, pady=(0, 6))

        left = ttk.Frame(paned, width=300, padding=8)
        right = ttk.Frame(paned, padding=8)
        paned.add(left, weight=1)
        paned.add(right, weight=4)

        # 左侧参数
        ttk.Label(left, text="参数设置", font=FONT_UI_BOLD).pack(anchor="w")
        self.var_window = tk.IntVar(value=50)
        ttk.Label(left, text="统计窗口（期，0=全部）").pack(anchor="w", pady=(10, 2))
        ttk.Combobox(
            left, textvariable=self.var_window,
            values=[30, 50, 100, 200, 0], state="readonly",
            font=FONT_UI,
        ).pack(fill="x")

        self.var_strategy = tk.StringVar(value="mixed")
        ttk.Label(left, text="生成策略").pack(anchor="w", pady=(14, 2))
        for value, label in [
            ("random", "纯随机"),
            ("hot", "热号加权"),
            ("cold", "冷号回补"),
            ("mixed", "冷热混合"),
        ]:
            ttk.Radiobutton(
                left, text=label, value=value,
                variable=self.var_strategy,
            ).pack(anchor="w")

        self.var_sum_min = tk.IntVar(value=70)
        self.var_sum_max = tk.IntVar(value=130)
        ttk.Label(left, text="红球和值范围").pack(anchor="w", pady=(14, 2))
        sum_frame = ttk.Frame(left)
        sum_frame.pack(fill="x")
        ttk.Entry(sum_frame, textvariable=self.var_sum_min, width=8).pack(side="left")
        ttk.Label(sum_frame, text="~").pack(side="left", padx=4)
        ttk.Entry(sum_frame, textvariable=self.var_sum_max, width=8).pack(side="left")

        self.var_seed = tk.StringVar(value="")
        ttk.Label(left, text="随机种子（留空=随机）").pack(anchor="w", pady=(14, 2))
        ttk.Entry(left, textvariable=self.var_seed).pack(fill="x")

        # ---- 智能选号（独立模块） ----
        ttk.Label(left, text="智能选号", font=FONT_UI_BOLD).pack(anchor="w", pady=(14, 2))
        ttk.Label(
            left,
            text="综合 红球频率 / 蓝球频率 / 红球遗漏 / 奇偶比 / 和值分布 / 三区比\n"
                 "及连号·重号·覆盖度，按统计概率打分选号",
            font=("宋体", 12),
        ).pack(anchor="w")
        self.var_smart_groups = tk.IntVar(value=GENERATE_GROUP_COUNT)
        smart_row = ttk.Frame(left)
        smart_row.pack(fill="x", pady=(4, 2))
        ttk.Label(smart_row, text="号组数量").pack(side="left")
        ttk.Spinbox(
            smart_row, from_=1, to=50, width=6,
            textvariable=self.var_smart_groups, font=FONT_UI,
        ).pack(side="left", padx=6)
        ttk.Button(
            left, text="智能选号", command=self.on_smart_pick,
        ).pack(fill="x", pady=(4, 6))

        self.progress = ttk.Progressbar(left, mode="determinate")
        self.progress.pack(fill="x", pady=18)

        # 右侧 Notebook
        self.notebook = ttk.Notebook(right)
        self.notebook.pack(fill="both", expand=True)
        self.tab_data = ttk.Frame(self.notebook)
        self.tab_analysis = ttk.Frame(self.notebook)
        self.tab_chart = ttk.Frame(self.notebook)
        self.tab_result = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_data, text="开奖数据")
        self.notebook.add(self.tab_analysis, text="统计分析")
        self.notebook.add(self.tab_chart, text="图表")
        self.notebook.add(self.tab_result, text="生成结果")

        self._build_data_tab()
        self._build_analysis_tab()
        self._build_result_tab()
        # 图表页：顶部按钮组 + 下方 ChartPanel 画布
        chart_top = ttk.Frame(self.tab_chart)
        chart_top.pack(fill="x", pady=(4, 2))
        chart_methods = [
            ("红球频率", self._draw_chart_red_freq),
            ("蓝球频率", self._draw_chart_blue_freq),
            ("红球遗漏", self._draw_chart_red_missing),
            ("和值分布", self._draw_chart_sum),
            ("奇偶比", self._draw_chart_odd_even),
            ("三区比", self._draw_chart_zone),
        ]
        for text, cmd in chart_methods:
            ttk.Button(chart_top, text=text, command=cmd).pack(side="left", padx=4)
        chart_body = ttk.Frame(self.tab_chart)
        chart_body.pack(fill="both", expand=True, pady=(0, 4))
        self.chart_panel = ChartPanel(chart_body)
        # ChartPanel 本身是 tk.Frame，必须 pack 进 chart_body，
        # 否则画布永远 1x1、切到图表页时拿到的是未布局的空画布。
        self.chart_panel.pack(fill="both", expand=True)

    # ---------- 图表页：各类型绘制（均需先有分析结果） ----------
    def _draw_chart_red_freq(self):
        self._render_chart(lambda: self.chart_panel.draw_red_freq(
            self._last_analysis.red_freq))

    def _draw_chart_blue_freq(self):
        self._render_chart(lambda: self.chart_panel.draw_blue_freq(
            self._last_analysis.blue_freq))

    def _draw_chart_red_missing(self):
        self._render_chart(lambda: self.chart_panel.draw_red_missing(
            self._last_analysis.red_missing))

    def _draw_chart_sum(self):
        self._render_chart(lambda: self.chart_panel.draw_sum_hist(
            self._last_analysis.sum_dist))

    def _draw_chart_odd_even(self):
        self._render_chart(lambda: self.chart_panel.draw_odd_even_pie(
            self._last_analysis.odd_even))

    def _draw_chart_zone(self):
        self._render_chart(lambda: self.chart_panel.draw_zone_ratio(
            self._last_analysis.zone_ratio))

    def _render_chart(self, draw_fn) -> None:
        """统一的图表绘制流程：确保先有分析结果、切到图表页、
        等待画布完成布局（拿到真实尺寸）后再绘制。

        解决 Notebook 标签页刚切换时画布还是 1x1、直接绘制会因
        绘图区为 0 而提前返回的问题。
        """
        if self._last_analysis is None:
            auto_close_tip(self, "提示", "请先执行数据分析。", kind="warning")
            return
        self.notebook.select(self.tab_chart)

        def _do_draw():
            if not self.winfo_exists():
                return
            draw_fn()
            self.update_idletasks()
            w = self.chart_panel.canvas.winfo_width()
            h = self.chart_panel.canvas.winfo_height()
            if w < 100 or h < 80:
                # 画布尚未布局完成，等 50ms 后重试
                self.after(50, _do_draw)

        _do_draw()

    # ---------- 日志区：固定 200px，带复制/清空 ----------
    def _build_log(self):
        frame = ttk.LabelFrame(self, text="运行日志", padding=6)
        frame.pack(fill="x", padx=10, pady=(0, 10))

        btn_row = ttk.Frame(frame)
        btn_row.pack(fill="x", pady=(0, 4))
        ttk.Button(btn_row, text="复制日志", command=self.copy_log).pack(side="right")
        ttk.Button(btn_row, text="清空日志", command=self.clear_log).pack(side="right", padx=6)

        self.log_text = tk.Text(
            frame, height=14, font=FONT_LOG, wrap="word",
            state="disabled", background="#f6f8fa"
        )
        self.log_text.pack(fill="both", expand=True)

    def _build_data_tab(self):
        cols = ("issue", "date", "reds", "blue", "sum")
        self.data_tree = ttk.Treeview(self.tab_data, columns=cols, show="headings")
        for c, w, t in zip(cols, (110, 130, 260, 80, 90),
                           ("期号", "日期", "红球", "蓝球", "和值")):
            self.data_tree.heading(c, text=t)
            self.data_tree.column(c, width=w, anchor="center")
        vsb = ttk.Scrollbar(self.tab_data, orient="vertical",
                            command=self.data_tree.yview)
        self.data_tree.configure(yscrollcommand=vsb.set)
        self.data_tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.refresh_data_table()

    def _build_analysis_tab(self):
        self.analysis_tree = ttk.Treeview(
            self.tab_analysis,
            columns=("num", "count", "rate", "missing"),
            show="headings",
        )
        for c, t in zip(("num", "count", "rate", "missing"),
                        ("号码", "出现次数", "频率", "遗漏期数")):
            self.analysis_tree.heading(c, text=t)
            self.analysis_tree.column(c, width=120, anchor="center")
        self.analysis_tree.pack(fill="both", expand=True, pady=(0, 4))

        # 任务4：号码重复出现间隔天数统计表
        ttk.Label(self.tab_analysis, text="号码重复出现间隔天数统计（相邻两次出现的天数间隔）",
                  font=FONT_UI_BOLD).pack(anchor="w", pady=(4, 0))
        self.interval_tree = ttk.Treeview(
            self.tab_analysis,
            columns=("num", "type", "avg", "min", "max", "cur", "times"),
            show="headings",
        )
        for c, t in zip(("num", "type", "avg", "min", "max", "cur", "times"),
                        ("号码", "球类", "平均间隔(天)", "最短(天)", "最长(天)", "当前未现(天)", "出现次数")):
            self.interval_tree.heading(c, text=t)
            self.interval_tree.column(c, width=90, anchor="center")
        self.interval_tree.pack(fill="both", expand=True)

    def _build_result_tab(self):
        cols = ("seq", "reds", "blue", "sum", "odd_even", "zone", "consec", "repeat")
        self.result_tree = ttk.Treeview(
            self.tab_result, columns=cols, show="headings",
        )
        for c, t, w in zip(
            cols, ("序号", "红球", "蓝球", "和值", "奇偶", "三区", "连号", "重号"),
            (60, 260, 80, 80, 80, 100, 80, 80),
        ):
            self.result_tree.heading(c, text=t)
            self.result_tree.column(c, width=w, anchor="center")
        self.result_tree.pack(fill="both", expand=True)
        self.result_tree.tag_configure("red", foreground="#d12f43")
        self.result_tree.tag_configure("blue", foreground="#1f6feb")

        # 结果页底部操作按钮
        ops = ttk.Frame(self.tab_result)
        ops.pack(fill="x", side="bottom", pady=(4, 2))
        ttk.Button(ops, text="复制全部结果",
                   command=self.copy_all_results).pack(side="left", padx=6)
        ttk.Button(ops, text="导出 CSV",
                   command=self.export_groups_csv).pack(side="left", padx=6)
        ttk.Button(ops, text="导出 TXT",
                   command=self.export_groups_txt).pack(side="left", padx=6)
        ttk.Button(ops, text="查看选号",
                   command=self.on_view_batches).pack(side="left", padx=6)

    # ---------- 事件 ----------
    def on_download(self):
        if self._busy:
            return
        self._set_busy(True)
        self.log_bus.info("开始自动下载（增量模式）……")

        def worker():
            try:
                added, updated = self.downloader.download_cwl(
                    incremental=True,
                    progress_cb=lambda p, t, m: self.msg_queue.put(
                        ("progress", p, t, m)),
                )
                self.msg_queue.put(
                    ("done", f"下载完成：新增 {added} 条，更新 {updated} 条。")
                )
                self.msg_queue.put(("refresh_data", None))
            except Exception as exc:
                self.msg_queue.put(("error", f"下载失败：{exc}"))
            finally:
                self.msg_queue.put(("idle", None))

        threading.Thread(target=worker, daemon=True).start()

    def on_manual_input(self):
        """弹出手动录入窗口（单条 + 批量）。"""
        ManualInputDialog(self)

    def on_analyze(self):
        if self._busy:
            return
        window = self.var_window.get()
        self._set_busy(True)

        def worker():
            try:
                result = self.analyzer.analyze(window)
                self.msg_queue.put(("analysis", result))
            except Exception as exc:
                self.msg_queue.put(("error", f"分析失败：{exc}"))
            finally:
                self.msg_queue.put(("idle", None))

        threading.Thread(target=worker, daemon=True).start()

    def on_chart(self):
        # 顶部"图表显示"按钮：走统一的 _render_chart 流程
        # （等待画布布局完成后绘制红球频率图，默认展示）
        self._render_chart(lambda: self.chart_panel.draw_red_freq(
            self._last_analysis.red_freq))

    def on_generate(self):
        if self._busy:
            return
        if self._last_analysis is None:
            auto_close_tip(self, "提示", "请先执行数据分析。", kind="warning")
            return
        self._set_busy(True)
        # 主线程先读取所有 Tk 变量，再传入后台线程（避免跨线程访问 Tcl）
        strategy = self.var_strategy.get()
        win = self.var_window.get()
        seed_val = int(self.var_seed.get()) if self.var_seed.get().strip() else None
        sum_min = self.var_sum_min.get()
        sum_max = self.var_sum_max.get()

        def worker():
            try:
                params = GenerateParams(
                    strategy=strategy,
                    window=win,
                    group_count=GENERATE_GROUP_COUNT,
                    seed=seed_val,
                    sum_min=sum_min,
                    sum_max=sum_max,
                )
                latest = self._latest_reds()
                generator = NumberGenerator(self._last_analysis, latest)
                groups = generator.generate(params)

                gen_db = GenerateDB(GenerateDB.new_file_path())
                snapshot = {
                    "window": self._last_analysis.window,
                    "total": self._last_analysis.total,
                    "latest_issue": self._last_analysis.summary["latest_issue"],
                    "red_hot": self._last_analysis.summary["red_hot"],
                    "red_cold": self._last_analysis.summary["red_cold"],
                    "blue_hot": self._last_analysis.summary["blue_hot"],
                    "blue_cold": self._last_analysis.summary["blue_cold"],
                    "avg_sum": self._last_analysis.summary["avg_sum"],
                }
                batch_id = gen_db.save_batch(
                    params, groups, snapshot,
                    self._last_analysis.summary["latest_issue"]
                )
                self.msg_queue.put(
                    ("generated", (groups, gen_db.file_path, batch_id))
                )
            except Exception as exc:
                self.msg_queue.put(("error", f"生成失败：{exc}"))
            finally:
                self.msg_queue.put(("idle", None))

        threading.Thread(target=worker, daemon=True).start()

    def on_smart_pick(self):
        """智能选号：调用独立模块 SmartPicker，按统计概率打分选出指定号组数量。"""
        if self._busy:
            return
        if self._last_analysis is None:
            auto_close_tip(self, "提示", "请先执行数据分析。", kind="warning")
            return

        try:
            group_count = self.var_smart_groups.get()
            if group_count < 1 or group_count > 50:
                auto_close_tip(self, "提示", "号组数量须在 1~50 之间。",
                               kind="warning")
                return
        except tk.TclError:
            auto_close_tip(self, "提示", "号组数量须为整数。", kind="warning")
            return

        self._set_busy(True)
        # 关键：所有 Tk 变量必须在主线程读取，再传入 worker。
        # 后台线程调用 tk.IntVar.get()/StringVar.get() 会触碰 Tcl 主循环，
        # 报 "main thread is not in main loop"。
        seed_val = int(self.var_seed.get()) if self.var_seed.get().strip() else None
        sum_min = self.var_sum_min.get()
        sum_max = self.var_sum_max.get()
        win = self._last_analysis.window

        def worker():
            try:
                params = SmartParams(
                    window=win,
                    group_count=group_count,
                    seed=seed_val,
                    sum_min=sum_min,
                    sum_max=sum_max,
                )
                latest = self._latest_reds()
                # 任务1：自动排除历史开奖号码 —— 收集全部历史的
                # (红球升序元组, 蓝球) 组合作为排除集，避免智能选号产出
                # 与任何一期历史开奖完全相同的组合。
                exclude_combos = self._history_exclude_combos()
                picker = SmartPicker(self._last_analysis, latest, exclude_combos)
                groups = picker.pick(params)

                # 智能选号结果落库：strategy 标记为 smart，便于与随机生成区分
                smart_params = GenerateParams(
                    strategy="smart",
                    window=params.window,
                    group_count=params.group_count,
                    seed=params.seed,
                    sum_min=params.sum_min,
                    sum_max=params.sum_max,
                )
                gen_db = GenerateDB(GenerateDB.new_file_path())
                snapshot = {
                    "window": self._last_analysis.window,
                    "total": self._last_analysis.total,
                    "latest_issue": self._last_analysis.summary["latest_issue"],
                    "red_hot": self._last_analysis.summary["red_hot"],
                    "red_cold": self._last_analysis.summary["red_cold"],
                    "blue_hot": self._last_analysis.summary["blue_hot"],
                    "blue_cold": self._last_analysis.summary["blue_cold"],
                    "avg_sum": self._last_analysis.summary["avg_sum"],
                }
                batch_id = gen_db.save_batch(
                    smart_params, groups, snapshot,
                    self._last_analysis.summary["latest_issue"],
                )
                self.msg_queue.put(
                    ("generated", (groups, gen_db.file_path, batch_id))
                )
            except Exception as exc:
                self.msg_queue.put(("error", f"智能选号失败：{exc}"))
            finally:
                self.msg_queue.put(("idle", None))

        threading.Thread(target=worker, daemon=True).start()

    def on_export(self):
        """导出历史数据为 CSV（默认）。"""
        if not self._last_groups:
            return
        self.export_groups_csv()

    def export_groups_csv(self):
        if not self._last_groups:
            auto_close_tip(self, "提示", "没有可导出的生成结果。", kind="warning")
            return
        out = filedialog.asksaveasfilename(
            parent=self, defaultextension=".csv",
            initialfile="ssq_result.csv",
            filetypes=[("CSV 文件", "*.csv")],
        )
        if out:
            n = Exporter.export_groups_csv(self._last_groups, out)
            self.log_bus.info(f"已导出 {n} 组到：{out}")
            auto_close_tip(self, "成功", f"已导出 {n} 组。", kind="success")

    def export_groups_txt(self):
        if not self._last_groups:
            auto_close_tip(self, "提示", "没有可导出的生成结果。", kind="warning")
            return
        out = filedialog.asksaveasfilename(
            parent=self, defaultextension=".txt",
            initialfile="ssq_result.txt",
            filetypes=[("TXT 文件", "*.txt")],
        )
        if out:
            n = Exporter.export_groups_txt(self._last_groups, out)
            self.log_bus.info(f"已导出 {n} 组到：{out}")
            auto_close_tip(self, "成功", f"已导出 {n} 组。", kind="success")

    def export_history_csv(self):
        out = filedialog.asksaveasfilename(
            parent=self, defaultextension=".csv",
            initialfile="ssq_history.csv",
            filetypes=[("CSV 文件", "*.csv")],
        )
        if out:
            n = Exporter.export_history_csv(self.db, out)
            self.log_bus.info(f"已导出 {n} 期历史数据到：{out}")
            auto_close_tip(self, "成功", f"已导出 {n} 期历史数据。", kind="success")

    def open_generated_dir(self):
        """跨平台打开生成目录；Windows 用 explorer，Linux/macOS 用 xdg-open/open。"""
        try:
            if platform.system() == "Windows":
                os.startfile(str(GENERATED_DIR))
            elif platform.system() == "Darwin":
                os.system(f"open '{GENERATED_DIR}'")
            else:
                os.system(f"xdg-open '{GENERATED_DIR}'")
        except Exception as exc:
            self.log_bus.error(f"无法打开生成目录：{exc}")
            error_dialog(self, "错误", f"无法打开生成目录：\n{exc}\n目录路径：{GENERATED_DIR}")

    def on_view_batches(self):
        """任务3：查看选号 —— 浏览 data/generated/ 下所有历史生成批次，
        点选某批次可将其号码载入结果页（并设为 _last_groups 以便导出）。"""
        batches = GenerateDB.list_batches()
        if not batches:
            auto_close_tip(self, "提示", "暂无历史生成批次。\n请先「生成号码」或「智能选号」。",
                           kind="warning")
            return
        ViewBatchesDialog(self, batches)

    def copy_all_results(self):
        if not self._last_groups:
            auto_close_tip(self, "提示", "没有可复制的生成结果。", kind="warning")
            return
        text = Exporter.copy_groups_text(self._last_groups)
        self.clipboard_clear()
        self.clipboard_append(text)
        self.log_bus.info("生成结果已复制到剪贴板。")
        auto_close_tip(self, "成功", "结果已复制到剪贴板。", kind="success")

    # ---------- 队列轮询 ----------
    def _poll_queue(self):
        try:
            while True:
                item = self.msg_queue.get_nowait()
                kind = item[0]
                if kind == "log":
                    _, level, msg, ts = item
                    self._append_log(f"[{ts}] [{level}] {msg}")
                elif kind == "progress":
                    _, p, t, m = item
                    self.progress["maximum"] = max(t, 1)
                    self.progress["value"] = p
                    self._append_log(m)
                elif kind == "done":
                    self._append_log(item[1])
                    auto_close_tip(self, "完成", item[1], kind="success")
                elif kind == "error":
                    self._append_log(item[1])
                    error_dialog(self, "错误", item[1])
                elif kind == "refresh_data":
                    self.refresh_data_table()
                elif kind == "analysis":
                    self._last_analysis = item[1]
                    self._render_analysis(item[1])
                    self.notebook.select(self.tab_analysis)
                    self.log_bus.info("分析完成。")
                elif kind == "generated":
                    groups, path, batch_id = item[1]
                    self._last_groups = groups
                    self._last_gen_db_path = path
                    self._render_result(groups)
                    self.notebook.select(self.tab_result)
                    auto_close_tip(
                        self, "生成完成",
                        f"已生成 {len(groups)} 组，保存至：\n{path}",
                        kind="success", duration=1500
                    )
                elif kind == "idle":
                    self._set_busy(False)
        except queue.Empty:
            pass
        self.after(120, self._poll_queue)

    # ---------- 渲染 ----------
    def _append_log(self, text: str):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", text + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def copy_log(self):
        text = self.log_text.get("1.0", "end").strip()
        self.clipboard_clear()
        self.clipboard_append(text)
        auto_close_tip(self, "提示", "日志已复制到剪贴板。", kind="success")

    def clear_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def refresh_data_table(self):
        for row in self.data_tree.get_children():
            self.data_tree.delete(row)
        for r in self.db.fetch_all(limit=500):
            reds = " ".join(f"{r[f'red{i}']:02d}" for i in range(1, 7))
            self.data_tree.insert(
                "", "end",
                values=(r["issue"], r["draw_date"] or "-", reds,
                         f"{r['blue']:02d}", r["red_sum"])
            )

    def _render_analysis(self, result):
        import polars as pl
        for row in self.analysis_tree.get_children():
            self.analysis_tree.delete(row)
        # red_freq 只有 num/count/rate 三列；把 red_missing 的遗漏值按 num
        # 左连接进来，再逐行渲染"号码/次数/频率/遗漏"四列。
        merged = result.red_freq.join(
            result.red_missing.select(["num", "missing"]), on="num", how="left"
        )
        for r in merged.iter_rows(named=True):
            self.analysis_tree.insert(
                "", "end",
                values=(f"{r['num']:02d}", r["count"],
                        f"{r['rate'] * 100:.2f}%", r["missing"])
            )

        # 任务4：号码重复出现间隔天数统计
        self._render_interval_stats(result)

        s = result.summary
        self.log_bus.info(
            f"统计完成：窗口={result.window or '全部'}，共 {result.total} 期；"
            f"最新期号 {s['latest_issue']}；热号 {s['red_hot']}；"
            f"冷号 {s['red_cold']}；蓝球热 {s['blue_hot']}；平均和值 {s['avg_sum']}"
        )

    def _render_interval_stats(self, result):
        """把号码重复出现间隔天数统计渲染到 interval_tree。"""
        for row in self.interval_tree.get_children():
            self.interval_tree.delete(row)
        try:
            win = result.window or 0
            # interval 统计需按时间序取历史行；window=0 表示全部
            limit = None if win == 0 else win
            rows = self.db.fetch_all(limit=limit)
            rows = [dict(r) for r in rows]
            # fetch_all 默认 issue DESC，间隔计算需升序
            rows.reverse()
            stats = compute_interval_stats(rows)
            for num, st in sorted(stats.get("red", {}).items()):
                self.interval_tree.insert(
                    "", "end",
                    values=(f"{num:02d}", "红球", st["avg"], st["min"],
                            st["max"], st["cur_missing_days"], st["times"]),
                    tags=("red",))
            for num, st in sorted(stats.get("blue", {}).items()):
                self.interval_tree.insert(
                    "", "end",
                    values=(f"{num:02d}", "蓝球", st["avg"], st["min"],
                            st["max"], st["cur_missing_days"], st["times"]),
                    tags=("blue",))
        except Exception as exc:
            self.log_bus.error(f"间隔天数统计失败：{exc}")

    def _render_result(self, groups):
        for row in self.result_tree.get_children():
            self.result_tree.delete(row)
        for i, g in enumerate(groups, 1):
            reds = " ".join(f"{n:02d}" for n in g["reds"])
            self.result_tree.insert(
                "", "end",
                values=(i, reds, f"{g['blue']:02d}", g["red_sum"],
                        g["odd_even"], g["zone_ratio"],
                        g["consecutive"], g["repeat_last"]),
                tags=("red",)
            )

    def _latest_reds(self):
        rows = self.db.fetch_all(limit=1)
        if not rows:
            return []
        r = rows[0]
        return [r[f"red{i}"] for i in range(1, 7)]

    def _history_exclude_combos(self) -> set[tuple]:
        """收集全部历史开奖的 (红球升序元组, 蓝球) 组合，供智能选号排除。

        读 2000+ 期，一次构建，O(n) 完成；结果在 worker 线程里用。
        """
        combos: set[tuple] = set()
        for r in self.db.fetch_all(limit=None):
            reds = tuple(sorted(r[f"red{i}"] for i in range(1, 7)))
            combos.add((reds, r["blue"]))
        return combos

    def _set_busy(self, busy: bool):
        self._busy = busy
        self.configure(cursor="watch" if busy else "")


class ManualInputDialog(tk.Toplevel):
    """手动录入：单条 + 批量粘贴。"""

    def __init__(self, master: MainWindow):
        super().__init__(master)
        self.title("手动录入开奖数据")
        self.geometry("720x560")
        self.master_app = master
        self._build()

    def _build(self):
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=10, pady=10)

        single = ttk.Frame(nb, padding=10)
        batch = ttk.Frame(nb, padding=10)
        nb.add(single, text="单条录入")
        nb.add(batch, text="批量粘贴")

        # 单条
        self.var_issue = tk.StringVar()
        self.var_date = tk.StringVar()
        self.var_reds = tk.StringVar()
        self.var_blue = tk.StringVar()
        for i, (label, var) in enumerate([
            ("期号（7位，如 2026139）", self.var_issue),
            ("开奖日期（可选，YYYY-MM-DD）", self.var_date),
            ("红球（6个，空格/逗号分隔）", self.var_reds),
            ("蓝球（1个）", self.var_blue),
        ]):
            ttk.Label(single, text=label).grid(row=i, column=0, sticky="w", pady=6)
            ttk.Entry(single, textvariable=var, font=FONT_UI).grid(
                row=i, column=1, sticky="ew", pady=6)
        single.columnconfigure(1, weight=1)
        ttk.Button(single, text="保存单条", command=self.save_single).grid(
            row=4, column=1, sticky="e", pady=12)

        # 批量
        ttk.Label(
            batch,
            text="每行一期：期号 [日期] 红球6个 蓝球1个，例如：\n"
                 "2026139 2026-12-03 01 05 09 17 24 33 04"
        ).pack(anchor="w")
        self.batch_text = tk.Text(batch, height=14, font=FONT_LOG)
        self.batch_text.pack(fill="both", expand=True, pady=8)
        ttk.Button(batch, text="解析并保存", command=self.save_batch).pack(anchor="e")

    def save_single(self):
        try:
            self.master_app.manual_service.add_single(
                self.var_issue.get(), self.var_date.get(),
                self.var_reds.get(), self.var_blue.get()
            )
            auto_close_tip(self, "成功", "单条数据已保存。", kind="success")
            self.master_app.refresh_data_table()
            self.destroy()
        except Exception as exc:
            # 错误保留弹窗；同时写入日志
            self.master_app.log_bus.error(f"单条录入失败：{exc}")
            error_dialog(self, "录入失败", str(exc))

    def save_batch(self):
        text = self.batch_text.get("1.0", "end")
        added, updated, errors = self.master_app.manual_service.add_batch(text)
        self.master_app.refresh_data_table()
        if errors:
            error_dialog(
                self, "部分行解析失败",
                f"成功 {added + updated} 条，失败 {len(errors)} 行，"
                f"详情见日志区。"
            )
        else:
            auto_close_tip(
                self, "成功",
                f"批量保存完成：新增 {added}，更新 {updated}。",
                kind="success"
            )
        self.destroy()


class ViewBatchesDialog(tk.Toplevel):
    """查看选号：浏览历史生成批次，载入号码到主窗口结果页。"""

    def __init__(self, master, batches: list[dict]):
        super().__init__(master)
        self.title("查看选号 - 历史生成批次")
        self.geometry("880x680")
        self.master_app = master

        # 上：批次列表
        ttk.Label(self, text="历史批次（点击载入号码）",
                  font=FONT_UI_BOLD).pack(anchor="w", padx=10, pady=(8, 2))
        cols = ("time", "strategy", "window", "groups", "latest")
        self.batch_tree = ttk.Treeview(
            self, columns=cols, show="headings", height=5)
        for c, w, t in zip(cols, (150, 90, 80, 80, 130),
                           ("生成时间", "策略", "窗口", "组数", "截至期号")):
            self.batch_tree.heading(c, text=t)
            self.batch_tree.column(c, width=w, anchor="center")
        self.batch_tree.pack(fill="both", expand=True, padx=10, pady=(0, 4))
        for i, b in enumerate(batches):
            strat = b["strategy"] or "-"
            self.batch_tree.insert(
                "", "end", iid=str(i),
                values=(b["created_at"], strat, b["window"],
                        b["group_count"], b["source_max_issue"] or "-"))
        self.batch_tree.bind("<Double-1>", self._on_double_click)
        ttk.Button(self, text="载入选中批次",
                   command=self._load_selected).pack(anchor="e", padx=10, pady=4)

        # 下：载入后的号码预览
        cols2 = ("seq", "reds", "blue", "sum", "odd_even", "zone",
                 "consec", "repeat")
        self.num_tree = ttk.Treeview(self, columns=cols2, show="headings",
                                     height=12)
        for c, t, w in zip(
            cols2, ("序号", "红球", "蓝球", "和值", "奇偶", "三区", "连号", "重号"),
            (50, 220, 60, 60, 70, 90, 60, 60)):
            self.num_tree.heading(c, text=t)
            self.num_tree.column(c, width=w, anchor="center")
        # 加垂直滚动条，组数多于可视行数时可上下滚动，10 组完整可见
        num_sb = ttk.Scrollbar(self, orient="vertical",
                               command=self.num_tree.yview)
        self.num_tree.configure(yscrollcommand=num_sb.set)
        self.num_tree.pack(side="left", fill="both", expand=True,
                           padx=(10, 0), pady=(0, 10))
        num_sb.pack(side="left", fill="y", padx=(0, 10))

        self._batches = batches
        # 默认选中首行，保证"载入选中批次"始终有目标；
        # 同时 grab 模态，避免焦点丢失导致按钮点击落空。
        if batches:
            self.batch_tree.selection_set("0")
            self.batch_tree.focus("0")
        self._load_selected()
        self.transient(master)
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _load_selected(self):
        sel = self.batch_tree.selection()
        if not sel:
            # 未选中时自动落到首行，避免"载入选中批次"无反应
            children = self.batch_tree.get_children()
            if not children:
                return
            sel = (children[0],)
        b = self._batches[int(sel[0])]
        try:
            gen_db = GenerateDB(Path(b["file"]))
            groups = gen_db.load_batch_numbers(b["batch_id"])
        except Exception as exc:
            self.master_app.log_bus.error(f"载入批次 {b['batch_id'][:8]} 失败：{exc}")
            return
        if not groups:
            self.master_app.log_bus.error(
                f"批次 {b['batch_id'][:8]} 无号码记录（文件可能已损坏）。")
            return
        for row in self.num_tree.get_children():
            self.num_tree.delete(row)
        for i, g in enumerate(groups, 1):
            reds = " ".join(f"{n:02d}" for n in g["reds"])
            self.num_tree.insert(
                "", "end",
                values=(i, reds, f"{g['blue']:02d}", g.get("red_sum", "-"),
                         g.get("odd_even", "-"), g.get("zone_ratio", "-"),
                         g.get("consecutive", "-"), g.get("repeat_last", "-")))
        # 同步到主窗口结果页 + 供导出
        self.master_app._last_groups = groups
        self.master_app._last_gen_db_path = b["file"]
        self.master_app._render_result(groups)
        self.master_app.notebook.select(self.master_app.tab_result)
        self.master_app.log_bus.info(
            f"载入批次 {b['batch_id'][:8]}（{b['created_at']}，"
            f"{b['strategy'] or '未知策略'}，{len(groups)} 组）")

    def _on_double_click(self, _event):
        sel = self.batch_tree.selection()
        if sel:
            self.batch_tree.selection_clear()
            self.batch_tree.selection_add(sel[0])
        self._load_selected()

    def destroy(self):
        try:
            self.grab_release()
        except tk.TclError:
            pass
        super().destroy()
