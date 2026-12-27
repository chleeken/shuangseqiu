# config.py
# -*- coding: utf-8 -*-
"""全局配置：路径、字体、接口、默认参数。"""
from __future__ import annotations

import sys
from pathlib import Path


def _app_root() -> Path:
    """开发态返回项目根目录；PyInstaller/Nuitka 打包后返回 EXE 所在目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


BASE_DIR = _app_root()
DATA_DIR = BASE_DIR / "data"
GENERATED_DIR = DATA_DIR / "generated"
LOG_DIR = BASE_DIR / "logs"

HISTORY_DB = DATA_DIR / "ssq_history.db"
GENERATED_INDEX_DB = GENERATED_DIR / "generated_index.db"

for _d in (DATA_DIR, GENERATED_DIR, LOG_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# 界面默认字体（用户指定：宋体 18 号）
FONT_FAMILY = "宋体"
FONT_SIZE = 18
FONT_UI = (FONT_FAMILY, FONT_SIZE)
FONT_UI_BOLD = (FONT_FAMILY, FONT_SIZE, "bold")
FONT_LOG = ("Consolas", 12)  # 日志等宽字体，中文回退由系统处理

# 数据源
CWL_API_URL = (
    "https://www.cwl.gov.cn/cwl_admin/front/cwlkj/search/kjxx/"
    "findDrawNotice"
)
CWL_REFERER = "https://www.cwl.gov.cn/ygkj/ssq/"
CWL_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36"
)

FALLBACK_500_URL = (
    "https://datachart.500.com/ssq/history/newinc/history.php"
)

# 下载参数
REQUEST_TIMEOUT = 15
RETRY_TIMES = 3
RETRY_BACKOFF = 1.5
PAGE_SIZE = 100
DOWNLOAD_INTERVAL = 1.0  # 秒，礼貌限速

# 生成参数
GENERATE_GROUP_COUNT = 10
RED_MIN, RED_MAX = 1, 33
BLUE_MIN, BLUE_MAX = 1, 16
