# app/db/history_db.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Iterable, Sequence

from config import HISTORY_DB


class HistoryDB:
    """历史开奖数据库访问对象。"""

    def __init__(self, db_path: Path = HISTORY_DB):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        # WAL：读写并发更安全，崩溃后可恢复；NORMAL 兼顾性能与安全
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA temp_store=MEMORY;")
        conn.execute("PRAGMA encoding='UTF-8';")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS draws (
                    issue       TEXT PRIMARY KEY,
                    draw_date   TEXT,
                    red1 INTEGER NOT NULL, red2 INTEGER NOT NULL,
                    red3 INTEGER NOT NULL, red4 INTEGER NOT NULL,
                    red5 INTEGER NOT NULL, red6 INTEGER NOT NULL,
                    blue        INTEGER NOT NULL,
                    red_sum     INTEGER,
                    odd_count   INTEGER,
                    zone_ratio  TEXT,
                    raw_json    TEXT,
                    source      TEXT,
                    updated_at  TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_draws_date  ON draws(draw_date);
                CREATE INDEX IF NOT EXISTS idx_draws_blue ON draws(blue);
                CREATE INDEX IF NOT EXISTS idx_draws_sum  ON draws(red_sum);

                CREATE TABLE IF NOT EXISTS sync_meta (
                    key        TEXT PRIMARY KEY,
                    value      TEXT,
                    updated_at TEXT
                );
                """
            )

    def max_issue(self) -> str | None:
        """返回本地最大期号；无数据时返回 None。"""
        with self._connect() as conn:
            row = conn.execute("SELECT MAX(issue) AS m FROM draws").fetchone()
            return row["m"] if row and row["m"] else None

    def count(self) -> int:
        with self._connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM draws").fetchone()[0]

    def upsert_many(self, records: Sequence[dict], batch_size: int = 200) -> tuple[int, int]:
        """批量插入/更新。返回 (新增数, 更新数)。"""
        if not records:
            return 0, 0
        now = datetime.now().isoformat(timespec="seconds")
        insert_sql = """
            INSERT INTO draws(issue, draw_date, red1, red2, red3, red4, red5, red6,
                              blue, red_sum, odd_count, zone_ratio, raw_json,
                              source, updated_at)
            VALUES (:issue, :draw_date, :red1, :red2, :red3, :red4, :red5, :red6,
                    :blue, :red_sum, :odd_count, :zone_ratio, :raw_json,
                    :source, :updated_at)
            ON CONFLICT(issue) DO UPDATE SET
                draw_date=excluded.draw_date,
                red1=excluded.red1, red2=excluded.red2, red3=excluded.red3,
                red4=excluded.red4, red5=excluded.red5, red6=excluded.red6,
                blue=excluded.blue, red_sum=excluded.red_sum,
                odd_count=excluded.odd_count, zone_ratio=excluded.zone_ratio,
                raw_json=excluded.raw_json, source=excluded.source,
                updated_at=excluded.updated_at
        """
        added = updated = 0
        with self._connect() as conn:
            for i in range(0, len(records), batch_size):
                batch = records[i:i + batch_size]
                # 先判断新增/更新，便于统计；同时补齐记录缺失的入库字段，
                # 避免上游 dict（如 validate_draw 产物）缺少 raw_json/updated_at 时
                # executemany 报 ProgrammingError
                issues = [r["issue"] for r in batch]
                placeholders = ",".join("?" * len(issues))
                existed = {
                    row[0] for row in conn.execute(
                        f"SELECT issue FROM draws WHERE issue IN ({placeholders})", issues
                    )
                }
                for r in batch:
                    r.setdefault("draw_date", "")
                    r.setdefault("red_sum", 0)
                    r.setdefault("odd_count", 0)
                    r.setdefault("zone_ratio", "")
                    r.setdefault("raw_json", "")
                    r.setdefault("source", "unknown")
                    r.setdefault("updated_at", now)
                    if r["issue"] in existed:
                        updated += 1
                    else:
                        added += 1
                conn.executemany(insert_sql, batch)
        return added, updated

    def set_meta(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO sync_meta(key, value, updated_at)
                   VALUES(?, ?, ?)
                   ON CONFLICT(key) DO UPDATE SET
                       value=excluded.value, updated_at=excluded.updated_at""",
                (key, value, datetime.now().isoformat(timespec="seconds")),
            )

    def get_meta(self, key: str, default: str | None = None) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM sync_meta WHERE key=?", (key,)
            ).fetchone()
            return row["value"] if row else default

    def fetch_all(self, limit: int | None = None) -> list[sqlite3.Row]:
        sql = "SELECT * FROM draws ORDER BY issue DESC"
        if limit:
            sql += f" LIMIT {int(limit)}"
        with self._connect() as conn:
            return conn.execute(sql).fetchall()
