# tests/test_ssq.py
# -*- coding: utf-8 -*-
"""双色球生成工具核心模块单元/集成测试。

运行：python -m pytest tests/test_ssq.py  或  python tests/test_ssq.py
覆盖：校验、批量解析、历史库 upsert、Polars 分析、号码生成、独立库、导出。
"""
from __future__ import annotations

import pathlib
import random
import shutil
import sys
import tempfile
import unittest

# 保证从项目根导入 app 包
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from app.db.generate_db import GenerateDB
from app.db.history_db import HistoryDB
from app.analyzer import Analyzer
from app.exporter import Exporter
from app.generator import GenerateParams, NumberGenerator
from app.utils.validators import parse_batch_text, validate_draw


def _make_records(n: int = 100, seed: int = 7) -> list[dict]:
    """生成 n 期随机但合法的历史记录。"""
    random.seed(seed)
    out = []
    for k in range(n):
        issue = f"{2026000 + k}"
        reds = sorted(random.sample(range(1, 34), 6))
        blue = random.randint(1, 16)
        out.append(validate_draw(issue, "2026-01-01", reds, blue))
    return out


class TestValidators(unittest.TestCase):
    def test_validate_normal(self):
        rec = validate_draw("2026139", "2026-12-03", [5, 1, 9, 17, 24, 33], 4)
        # 红球升序
        self.assertEqual(rec["red1"], 1)
        self.assertEqual(rec["red6"], 33)
        # 和值
        self.assertEqual(rec["red_sum"], 1 + 5 + 9 + 17 + 24 + 33)
        # 奇数个数：1,5,9,17,24,33 -> 1,5,9,17,33 为奇(5个)
        self.assertEqual(rec["odd_count"], 5)

    def test_validate_issue_not_7digit(self):
        with self.assertRaises(ValueError):
            validate_draw("20261", "", [1, 2, 3, 4, 5, 6], 4)

    def test_validate_red_dup(self):
        with self.assertRaises(ValueError):
            validate_draw("2026139", "", [5, 5, 9, 17, 24, 33], 4)

    def test_validate_blue_out_of_range(self):
        with self.assertRaises(ValueError):
            validate_draw("2026139", "", [1, 2, 3, 4, 5, 6], 17)

    def test_validate_red_count(self):
        with self.assertRaises(ValueError):
            validate_draw("2026139", "", [1, 2, 3, 4, 5], 4)

    def test_parse_batch_mixed(self):
        text = "\n".join([
            "2026139 2026-12-03 01 05 09 17 24 33 04",
            "2026140,02,04,06,08,10,12,05",
            "# 注释行",
            "2026141 03 07 11 15 19 23 06",
            "bad line",
        ])
        result = parse_batch_text(text)
        self.assertEqual(len(result.records), 3)
        self.assertEqual(len(result.errors), 1)


class TestHistoryDB(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = pathlib.Path(tempfile.mkdtemp())
        cls.db = HistoryDB(cls.tmp / "hist.db")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_upsert_counts(self):
        recs = _make_records(100)
        added, updated = self.db.upsert_many(recs)
        self.assertEqual(added, 100)
        self.assertEqual(updated, 0)
        self.assertEqual(self.db.count(), 100)
        self.assertEqual(self.db.max_issue(), "2026099")

    def test_upsert_idempotent(self):
        recs = _make_records(100)
        self.db.upsert_many(recs)
        added, updated = self.db.upsert_many(recs)
        self.assertEqual(added, 0)
        self.assertEqual(updated, 100)
        self.assertEqual(self.db.count(), 100)


class TestAnalyzer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = pathlib.Path(tempfile.mkdtemp())
        cls.db = HistoryDB(cls.tmp / "hist.db")
        cls.db.upsert_many(_make_records(100))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_frequency_totals(self):
        res = Analyzer(self.db).analyze(50)
        self.assertEqual(res.total, 50)
        red_total = sum(r["count"] for r in res.red_freq.iter_rows(named=True))
        blue_total = sum(r["count"] for r in res.blue_freq.iter_rows(named=True))
        self.assertEqual(red_total, 50 * 6)
        self.assertEqual(blue_total, 50)

    def test_no_data_raises(self):
        empty_tmp = pathlib.Path(tempfile.mkdtemp())
        try:
            empty_db = HistoryDB(empty_tmp / "empty.db")
            with self.assertRaises(RuntimeError):
                Analyzer(empty_db).analyze(50)
        finally:
            shutil.rmtree(empty_tmp, ignore_errors=True)


class TestGenerator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = pathlib.Path(tempfile.mkdtemp())
        cls.db = HistoryDB(cls.tmp / "hist.db")
        cls.db.upsert_many(_make_records(100))
        cls.res = Analyzer(cls.db).analyze(50)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_generate_10_unique_reproducible(self):
        gen = NumberGenerator(self.res, latest_reds=[1, 2, 3, 4, 5, 6])
        params = GenerateParams(strategy="mixed", window=50, seed=42)
        groups = gen.generate(params)
        self.assertEqual(len(groups), 10)
        # 组内 6 红球不重复
        for g in groups:
            self.assertEqual(len(set(g["reds"])), 6)
        # 组间不重复
        keys = {(tuple(g["reds"]), g["blue"]) for g in groups}
        self.assertEqual(len(keys), 10)
        # 同种子可复现
        gen2 = NumberGenerator(self.res, latest_reds=[1, 2, 3, 4, 5, 6])
        self.assertEqual(gen.generate(params), gen2.generate(params))

    def test_random_strategy(self):
        gen = NumberGenerator(self.res)
        groups = gen.generate(GenerateParams(strategy="random", seed=1))
        self.assertEqual(len(groups), 10)


class TestGenerateDB(unittest.TestCase):
    def test_save_and_load(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        try:
            recs = _make_records(100)
            db = HistoryDB(tmp / "hist.db")
            db.upsert_many(recs)
            res = Analyzer(db).analyze(50)
            gen = NumberGenerator(res)
            groups = gen.generate(GenerateParams(strategy="random", seed=1))

            gen_db = GenerateDB(GenerateDB.new_file_path())
            batch_id = gen_db.save_batch(
                GenerateParams(strategy="random", window=50, seed=1),
                groups,
                {"latest_issue": res.summary["latest_issue"]},
                res.summary["latest_issue"],
            )
            rows = gen_db.load_numbers(batch_id)
            self.assertEqual(len(rows), 10)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestExporter(unittest.TestCase):
    def test_export_csv_bom(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        try:
            groups = [
                {"reds": [1, 2, 3, 4, 5, 6], "blue": 7, "red_sum": 21,
                 "odd_even": "3:3", "zone_ratio": "3:3:0",
                 "consecutive": 5, "repeat_last": 0}
            ] * 10
            out = tmp / "r.csv"
            self.assertEqual(Exporter.export_groups_csv(groups, out), 10)
            self.assertTrue(out.read_bytes().startswith(b"\xef\xbb\xbf"))
            out2 = tmp / "r.txt"
            self.assertEqual(Exporter.export_groups_txt(groups, out2), 10)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
