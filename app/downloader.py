# app/downloader.py
# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import re
import time
from typing import Callable, Optional

import requests

from config import (
    CWL_API_URL, CWL_REFERER, CWL_USER_AGENT, FALLBACK_500_URL,
    PAGE_SIZE, REQUEST_TIMEOUT, RETRY_BACKOFF, RETRY_TIMES,
    DOWNLOAD_INTERVAL,
)
from app.db.history_db import HistoryDB
from app.utils.validators import validate_draw


class Downloader:
    def __init__(self, db: HistoryDB, log_cb: Callable[[str], None]):
        self.db = db
        self.log = log_cb
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": CWL_USER_AGENT,
            "Referer": CWL_REFERER,
            "Accept": "application/json, text/plain, */*",
        })

    # ---------- 主源：中国福彩网 ----------
    def _fetch_cwl_page(self, page_no: int, page_size: int,
                        issue_start: str = "", issue_end: str = "") -> dict:
        params = {
            "name": "ssq",
            "issueCount": "",
            "issueStart": issue_start,
            "issueEnd": issue_end,
            "dayStart": "",
            "dayEnd": "",
            "pageNo": page_no,
            "pageSize": page_size,
            "week": "",
            "systemType": "PC",
        }
        last_exc: Optional[Exception] = None
        for attempt in range(1, RETRY_TIMES + 1):
            try:
                resp = self.session.get(
                    CWL_API_URL, params=params, timeout=REQUEST_TIMEOUT
                )
                resp.raise_for_status()
                data = resp.json()
                if data.get("state") not in (0, "0"):
                    raise RuntimeError(f"接口返回异常：{data.get('message')}")
                return data
            except Exception as exc:  # 网络/解析异常统一重试
                last_exc = exc
                self.log(f"第 {page_no} 页请求失败（第 {attempt} 次）：{exc}")
                if attempt < RETRY_TIMES:
                    time.sleep(RETRY_BACKOFF ** attempt)
        raise RuntimeError(f"第 {page_no} 页重试 {RETRY_TIMES} 次仍失败") from last_exc

    @staticmethod
    def _parse_cwl_item(item: dict) -> dict:
        issue = str(item.get("code", "")).strip()
        date_raw = str(item.get("date", "")).strip()
        date = re.split(r"[（(]", date_raw)[0].strip()
        reds = [int(x) for x in str(item.get("red", "")).split(",") if x.strip()]
        blue = int(str(item.get("blue", "")).strip())
        record = validate_draw(issue, date, reds, blue)
        record["raw_json"] = json.dumps(item, ensure_ascii=False)
        record["source"] = "cwl"
        return record

    def download_cwl(self, incremental: bool = True,
                      progress_cb: Optional[Callable[[int, int, str], None]] = None
                      ) -> tuple[int, int]:
        """返回 (新增数, 更新数)。"""
        max_issue = self.db.max_issue()
        self.log(f"开始下载（增量={incremental}），本地最大期号：{max_issue or '无'}")

        # 增量：先拉最近 5 页（约 500 期），覆盖新开奖与可能的修正；
        # 若需要严格按 issueStart 补齐，可将 issue_start 设为 max_issue。
        start_page = 1
        total_pages = 1
        added = updated = 0
        page_no = start_page

        while page_no <= total_pages:
            data = self._fetch_cwl_page(page_no, PAGE_SIZE)
            total = int(data.get("total", 0))
            total_pages = (total + PAGE_SIZE - 1) // PAGE_SIZE if total else 1
            items = data.get("result", [])
            if not items:
                break

            records = []
            for item in items:
                try:
                    records.append(self._parse_cwl_item(item))
                except Exception as exc:
                    self.log(f"跳过异常记录：{exc} | {item}")

            a, u = self.db.upsert_many(records)
            added += a
            updated += u
            if progress_cb:
                progress_cb(page_no, total_pages,
                            f"第 {page_no}/{total_pages} 页，新增 {a}，更新 {u}")
            self.log(f"第 {page_no}/{total_pages} 页完成：新增 {a}，更新 {u}")

            # 增量模式：若本页全部为已存在数据且已越过本地最大期号，可提前结束
            if incremental and max_issue and page_no >= 2:
                oldest_in_page = min(r["issue"] for r in records)
                if oldest_in_page <= max_issue and a == 0:
                    self.log("增量数据已追平本地最新期号，提前结束分页。")
                    break

            page_no += 1
            time.sleep(DOWNLOAD_INTERVAL)

        self.db.set_meta("last_sync_at", time.strftime("%Y-%m-%d %H:%M:%S"))
        self.db.set_meta("last_issue", self.db.max_issue() or "")
        self.log(f"下载结束：新增 {added} 条，更新 {updated} 条，"
                 f"当前共 {self.db.count()} 期。")
        return added, updated

    # ---------- 备用源：500 彩票网 ----------
    def download_500(self, start_issue: str = "03001",
                    end_issue: str = "99999",
                    progress_cb: Optional[Callable[[int, int, str], None]] = None
                    ) -> tuple[int, int]:
        url = f"{FALLBACK_500_URL}?start={start_issue}&end={end_issue}"
        self.log(f"尝试备用源：{url}")
        resp = self.session.get(url, timeout=REQUEST_TIMEOUT)
        resp.encoding = "gb18030"  # 兼容 GBK/GB2312
        html = resp.text

        rows = re.findall(r'<tr class="t_tr1">(.*?)</tr>', html, re.S)
        if not rows:
            raise RuntimeError("备用源未解析到数据行，页面结构可能已变化。")

        records = []
        for row in rows:
            cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
            cells = [re.sub(r"<[^>]+>", "", c).replace("&nbsp;", " ").strip()
                     for c in cells]
            if len(cells) < 8:
                continue
            try:
                issue = cells[0]
                reds = [int(cells[i]) for i in range(1, 7)]
                blue = int(cells[7])
                record = validate_draw(issue, "", reds, blue)
                record["source"] = "500"
                records.append(record)
            except Exception as exc:
                self.log(f"备用源跳过异常行：{exc}")

        added, updated = self.db.upsert_many(records)
        if progress_cb:
            progress_cb(1, 1, f"解析 {len(records)} 条")
        self.log(f"备用源下载完成：新增 {added}，更新 {updated}。")
        return added, updated
