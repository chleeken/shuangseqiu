# app/exporter.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any


class Exporter:
    """将历史数据或生成结果导出为 CSV/TXT（UTF-8 BOM，便于 Excel 直接打开）。"""

    # ---------- 历史数据 ----------
    @staticmethod
    def export_history_csv(db, out_path: Path) -> int:
        """导出历史开奖数据为 CSV，返回导出条数。"""
        rows = db.fetch_all(limit=None)
        cols = ["issue", "draw_date", "red1", "red2", "red3", "red4",
                "red5", "red6", "blue", "red_sum", "odd_count",
                "zone_ratio", "source"]
        with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(cols)
            for r in rows:
                writer.writerow([r[c] for c in cols])
        return len(rows)

    @staticmethod
    def export_history_txt(db, out_path: Path) -> int:
        """导出历史开奖数据为 TXT，每行一期：期号 日期 红球6个 蓝球。"""
        out_path = Path(out_path)  # filedialog 返回 str，统一为 Path
        rows = db.fetch_all(limit=None)
        lines = []
        for r in rows:
            reds = " ".join(f"{r[f'red{i}']:02d}" for i in range(1, 7))
            lines.append(f"{r['issue']} {r['draw_date'] or ''} {reds} {r['blue']:02d}")
        out_path.write_text("\n".join(lines), encoding="utf-8-sig")
        return len(rows)

    # ---------- 生成结果 ----------
    @staticmethod
    def export_groups_csv(groups: list[dict[str, Any]], out_path: Path) -> int:
        """导出 10 组号码为 CSV。"""
        cols = ["seq", "red1", "red2", "red3", "red4", "red5", "red6",
                "blue", "red_sum", "odd_even", "zone_ratio",
                "consecutive", "repeat_last"]
        with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(cols)
            for i, g in enumerate(groups, 1):
                reds = g["reds"]
                writer.writerow([
                    i, reds[0], reds[1], reds[2], reds[3], reds[4], reds[5],
                    g["blue"], g["red_sum"], g["odd_even"], g["zone_ratio"],
                    g["consecutive"], g["repeat_last"],
                ])
        return len(groups)

    @staticmethod
    def export_groups_txt(groups: list[dict[str, Any]], out_path: Path) -> int:
        """导出 10 组号码为 TXT，每行一组：序号 红球6个 蓝球 和值 奇偶比 三区比。"""
        out_path = Path(out_path)  # filedialog 返回 str，统一为 Path
        lines = []
        for i, g in enumerate(groups, 1):
            reds = " ".join(f"{n:02d}" for n in g["reds"])
            lines.append(
                f"{i:02d}  红球: {reds}  蓝球: {g['blue']:02d}  "
                f"和值: {g['red_sum']:03d}  奇偶: {g['odd_even']}  三区: {g['zone_ratio']}"
            )
        out_path.write_text("\n".join(lines), encoding="utf-8-sig")
        return len(groups)

    @staticmethod
    def copy_groups_text(groups: list[dict[str, Any]]) -> str:
        """返回可复制的纯文本结果。"""
        lines = []
        for i, g in enumerate(groups, 1):
            reds = " ".join(f"{n:02d}" for n in g["reds"])
            lines.append(
                f"{i:02d}  红球: {reds}  蓝球: {g['blue']:02d}  "
                f"和值: {g['red_sum']:03d}"
            )
        return "\n".join(lines)
