# app/db/generate_db.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from config import GENERATED_DIR


class GenerateDB:
    def __init__(self, file_path: Path):
        self.file_path = Path(file_path)
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @staticmethod
    def new_file_path() -> Path:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        suffix = uuid.uuid4().hex[:4]
        return GENERATED_DIR / f"ssq_gen_{ts}_{suffix}.db"

    @staticmethod
    def list_batches() -> list[dict[str, Any]]:
        """列出 data/generated/ 下所有批次库中的 batch 记录（按时间倒序）。

        每个 .db 内含 1~N 个批次；返回 dict 列表，字段：
        file / batch_id / created_at / strategy / window / group_count /
        source_max_issue。供 UI「查看选号」浏览历史生成结果。
        """
        out: list[dict[str, Any]] = []
        if not GENERATED_DIR.exists():
            return out
        for f in sorted(GENERATED_DIR.glob("ssq_gen_*.db"), reverse=True):
            if f.name == "generated_index.db":
                continue
            try:
                conn = sqlite3.connect(f, timeout=10)
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    "SELECT batch_id, created_at, strategy, window, group_count,"
                    " source_max_issue FROM batch ORDER BY created_at DESC"
                ).fetchall()
                for r in rows:
                    out.append({
                        "file": str(f), "file_name": f.name,
                        "batch_id": r["batch_id"],
                        "created_at": r["created_at"],
                        "strategy": r["strategy"],
                        "window": r["window"],
                        "group_count": r["group_count"],
                        "source_max_issue": r["source_max_issue"],
                    })
                conn.close()
            except sqlite3.Error:
                # 文件损坏/占用时跳过，不影响其它批次
                continue
        return out

    def load_batch_numbers(self, batch_id: str) -> list[dict[str, Any]]:
        """读取某批次的全部号码，返回与 _render_result 兼容的 dict 列表。"""
        rows = self.load_numbers(batch_id)
        out = []
        for r in rows:
            reds = [r[f"red{i}"] for i in range(1, 7)]
            out.append({
                "reds": reds,
                "blue": r["blue"],
                "red_sum": r["red_sum"],
                "odd_count": r["odd_count"],
                "odd_even": (
                    f"{r['odd_count']}:{6 - r['odd_count']}"
                    if r["odd_count"] is not None else "-"),
                "zone_ratio": r["zone_ratio"],
                "consecutive": r["consecutive"],
                "repeat_last": r["repeat_last"],
            })
        return out

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.file_path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA encoding='UTF-8';")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS batch (
                    batch_id        TEXT PRIMARY KEY,
                    created_at      TEXT NOT NULL,
                    strategy        TEXT,
                    window          INTEGER,
                    group_count     INTEGER,
                    source_max_issue TEXT,
                    params_json     TEXT,
                    snapshot_json   TEXT
                );

                CREATE TABLE IF NOT EXISTS numbers (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id    TEXT NOT NULL,
                    seq         INTEGER NOT NULL,
                    red1 INTEGER, red2 INTEGER, red3 INTEGER,
                    red4 INTEGER, red5 INTEGER, red6 INTEGER,
                    blue        INTEGER,
                    red_sum     INTEGER,
                    odd_count   INTEGER,
                    zone_ratio  TEXT,
                    consecutive INTEGER,
                    repeat_last INTEGER,
                    created_at  TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_numbers_batch
                    ON numbers(batch_id, seq);
                """
            )

    def save_batch(self, params: Any, groups: list[dict[str, Any]],
                   snapshot: dict[str, Any], source_max_issue: str) -> str:
        batch_id = uuid.uuid4().hex
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO batch(
                    batch_id, created_at, strategy, window, group_count,
                    source_max_issue, params_json, snapshot_json)
                   VALUES(?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    batch_id, now, getattr(params, "strategy", ""),
                    getattr(params, "window", 0), len(groups),
                    source_max_issue,
                    json.dumps(params.__dict__ if hasattr(params, "__dict__")
                               else params, ensure_ascii=False),
                    json.dumps(snapshot, ensure_ascii=False, default=str),
                ),
            )
            rows = []
            for i, g in enumerate(groups, 1):
                reds = g["reds"]
                rows.append((
                    batch_id, i, *reds, g["blue"], g["red_sum"],
                    g["odd_count"], g["zone_ratio"], g["consecutive"],
                    g["repeat_last"], now,
                ))
            conn.executemany(
                """INSERT INTO numbers(
                    batch_id, seq, red1, red2, red3, red4, red5, red6,
                    blue, red_sum, odd_count, zone_ratio, consecutive,
                    repeat_last, created_at)
                   VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                rows,
            )
        return batch_id

    def load_numbers(self, batch_id: str) -> list[sqlite3.Row]:
        with self._connect() as conn:
            return conn.execute(
                "SELECT * FROM numbers WHERE batch_id=? ORDER BY seq",
                (batch_id,),
            ).fetchall()
