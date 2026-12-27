# app/manual_input.py
# -*- coding: utf-8 -*-
from app.db.history_db import HistoryDB
from app.utils.validators import parse_batch_text, validate_draw


class ManualInputService:
    def __init__(self, db: HistoryDB, log_bus):
        self.db = db
        self.log = log_bus

    def add_single(self, issue: str, date: str, reds_text: str,
                   blue_text: str) -> None:
        reds = [int(x) for x in reds_text.replace(",", " ").split()]
        blue = int(blue_text)
        record = validate_draw(issue, date, reds, blue)
        record["source"] = "manual"
        added, updated = self.db.upsert_many([record])
        self.log.info(f"单条录入成功：{issue}，新增 {added} / 更新 {updated}")

    def add_batch(self, text: str) -> tuple[int, int, list[str]]:
        result = parse_batch_text(text)
        if result.records:
            added, updated = self.db.upsert_many(result.records)
        else:
            added, updated = 0, 0
        for err in result.errors:
            self.log.error(err)
        self.log.info(
            f"批量录入完成：有效 {len(result.records)} 条，"
            f"新增 {added}，更新 {updated}，失败 {len(result.errors)} 行。"
        )
        return added, updated, result.errors
