# app/utils/validators.py
# -*- coding: utf-8 -*-
import re
from dataclasses import dataclass


@dataclass
class ParseResult:
    records: list[dict]
    errors: list[str]


def validate_draw(issue: str, draw_date: str, reds: list[int],
                  blue: int) -> dict:
    issue = str(issue).strip()
    if not re.fullmatch(r"\d{7}", issue):
        raise ValueError(f"期号格式错误：{issue}（应为 7 位数字）")
    if len(reds) != 6:
        raise ValueError(f"{issue} 红球数量应为 6 个，实际 {len(reds)} 个")
    if any(not (1 <= n <= 33) for n in reds):
        raise ValueError(f"{issue} 红球必须在 1~33 之间")
    if len(set(reds)) != 6:
        raise ValueError(f"{issue} 红球存在重复：{reds}")
    if not (1 <= blue <= 16):
        raise ValueError(f"{issue} 蓝球必须在 1~16 之间")
    reds = sorted(reds)
    return {
        "issue": issue,
        "draw_date": draw_date.strip(),
        "red1": reds[0], "red2": reds[1], "red3": reds[2],
        "red4": reds[3], "red5": reds[4], "red6": reds[5],
        "blue": blue,
        "red_sum": sum(reds),
        "odd_count": sum(n % 2 for n in reds),
        "zone_ratio": ":".join(str(sum(1 for n in reds if a <= n <= b))
                               for a, b in ((1, 11), (12, 22), (23, 33))),
        "source": "manual",
    }


def parse_batch_text(text: str) -> ParseResult:
    """解析批量粘贴文本。

    支持每行：
      2026139 01 05 09 17 24 33 04
      2026139,01,05,09,17,24,33,04
      2026139 2026-12-03 01 05 09 17 24 33 04
    期号后可带日期；最后一个数字为蓝球，其余 6 个为红球。
    """
    records, errors = [], []
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        tokens = re.split(r"[\s,，;；|]+", line)
        tokens = [t for t in tokens if t]
        try:
            if len(tokens) < 7:
                raise ValueError("字段不足，至少需要 期号+6红球+1蓝球")
            issue = tokens[0]
            # 可选日期：第二个 token 形如 2026-12-03 / 2026/12/03
            date = ""
            if len(tokens) >= 8 and re.match(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}", tokens[1]):
                date = tokens[1].replace("/", "-")
                nums = tokens[2:]
            else:
                nums = tokens[1:]
            if len(nums) != 7:
                raise ValueError(f"号码数量应为 7 个，实际 {len(nums)} 个")
            reds = [int(x) for x in nums[:6]]
            blue = int(nums[6])
            records.append(validate_draw(issue, date, reds, blue))
        except Exception as exc:  # 单行失败不影响其他行
            errors.append(f"第 {lineno} 行解析失败：{exc} | 原文：{line}")
    return ParseResult(records=records, errors=errors)
