# 双色球历史数据分析与号码生成工具（SSQ Analyzer）

本地桌面工具，完成「历史数据下载 → 手动录入 → 统计分析 → 图表展示 → 号码生成 → 独立存档」的完整闭环。

> **免责声明**：双色球开奖结果为独立随机事件。本工具中的频率、遗漏、冷热、和值、区间等统计均不具备预测未来开奖的能力，生成的号码仅为**随机/娱乐组合**，不构成任何购彩建议，不承诺中奖。请理性购彩、量力而行。

---

## 功能一览

| 功能 | 说明 |
| --- | --- |
| 自动下载 | 从中国福彩网官方接口（主）拉取历史数据；支持增量更新、分页、失败重试、进度显示 |
| 备用源 | 500 彩票网 HTML 页兜底；正则解析，按 GB18030 解码 |
| 手动录入 | 单条录入 + 批量粘贴，格式校验，错误行写日志不阻断 |
| 数据分析 | 红球/蓝球频率、遗漏、和值分布、奇偶比、三区比、连号、重号；统计窗口 30/50/100/200/全部 |
| 图表展示 | Matplotlib 嵌入 Tkinter：红球/蓝球频率、红球遗漏、和值分布、奇偶比、三区比 |
| 号码生成 | 纯随机 / 热号加权 / 冷号回补 / 冷热混合；一次固定 10 组，组内升序、组间去重；可配置和值/奇偶/三区/连号/重号过滤 |
| 独立存档 | 每次生成新建 `data/generated/ssq_gen_*.db`，保存批次参数、统计快照与 10 组明细 |
| 数据导出 | 生成结果 / 历史数据导出 CSV/TXT（UTF-8 BOM，Excel 直接打开不乱码） |

---

## 目录结构

```text
双色球/
├── run.py                     # 统一启动入口（开发/打包共用）
├── config.py                  # 路径、字体、接口、默认参数
├── requirements.txt
├── README.md
├── AGENTS.md / CLAUDE.md      # 开发规范
├── 双色球生成工具开发报告.md    # 设计文档
├── app/
│   ├── __init__.py
│   ├── utils/
│   │   ├── __init__.py
│   │   ├── logger.py          # 线程安全日志总线
│   │   ├── dialog.py          # 1 秒自动关闭提示 / 错误弹窗
│   │   └── validators.py      # 期号/号码校验、批量文本解析
│   ├── db/
│   │   ├── __init__.py
│   │   ├── history_db.py      # 历史库：建表、WAL、upsert、增量
│   │   └── generate_db.py     # 生成批次独立库
│   ├── downloader.py          # 官方接口主源 + 500 备用源、重试、分页
│   ├── manual_input.py        # 单条/批量录入服务
│   ├── analyzer.py            # Polars 统计分析
│   ├── generator.py           # 多种策略号码生成、去重、过滤
│   ├── charts.py              # Matplotlib 图表
│   ├── exporter.py            # CSV/TXT 导出
│   └── ui/
│       ├── __init__.py
│       └── main_window.py     # 主窗口、布局、按钮事件、线程调度
├── tests/
│   └── test_ssq.py            # 单元/集成测试
└── data/                      # 运行时自动创建
    ├── ssq_history.db         # 历史开奖主库
    └── generated/             # 每次生成的独立批次库
        └── ssq_gen_YYYYMMDD_HHMMSS_xxxx.db
```

---

## 运行环境

- Windows 10/11（64 位），**Python 3.10+**（当前开发环境为 3.14）
- 联网下载历史数据时需可访问中国福彩网；离线分析与生成不需要网络
- 运行依赖：`requests`（下载）、`polars`（统计）、`tkinter`（标准库，GUI 与手绘图表）
  - 图表为**纯 Tkinter Canvas 手绘**，不依赖 matplotlib，减少打包体积与字体配置问题

## 安装依赖

```bash
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
```

## 启动

```bash
python run.py
```

双击打包后的 EXE 亦可。

## 测试

```bash
python -m unittest tests.test_ssq -v
```

当前 14 项测试全部通过，覆盖：校验正常/边界/异常路径、批量解析、历史库 upsert 计数、Polars 频率合计校验、生成器 10 组去重与种子可复现、独立库读写、导出 CSV BOM。

---

## 使用流程

1. **自动下载**：点击顶部「自动下载」。首次全量拉取，再次点击为增量更新。进度条与日志区显示当前页、新增/更新数量。
2. **手动录入**：点击「手动录入」，可单条或批量粘贴。每行格式：
   ```text
   期号 [日期] 红球1 红球2 红球3 红球4 红球5 红球6 蓝球
   例：2026139 2026-12-03 01 05 09 17 24 33 04
   ```
3. **数据分析**：左侧选择统计窗口（30/50/100/200/全部），点击「数据分析」。结果在「统计分析」页，并输出热号/冷号/平均和值摘要。
4. **图表显示**：点击「图表显示」，或在「图表」页用顶部按钮切换红球频率/蓝球频率/红球遗漏/和值分布/奇偶比/三区比。
5. **生成号码**：选择策略与过滤条件，点击「生成号码(10组)」。结果在「生成结果」页，红球红色、蓝球蓝色；同时在 `data/generated/` 新建独立数据库。
6. **导出 / 复制**：结果页提供「复制全部结果」「导出 CSV」「导出 TXT」；顶部「导出结果」按钮导出当前生成结果；「打开生成目录」用资源管理器打开存档目录。

---

## 常见问题

| 现象 | 处理 |
| --- | --- |
| 下载失败/超时/403 | 网络受限或接口限流；降低频率、换网络，或改用「手动录入」/备用源 |
| 启动报 `version conflict for package Tcl` / `Can't find a usable init.tcl` | 继承的 Nuitka onefile 临时目录污染了 `TCL_LIBRARY`/`TK_LIBRARY` 环境变量，指向了版本不匹配的 Tcl（如 8.6.15 而当前 Python 需 8.6.12）。`run.py` 已在启动时自动清除这两个变量；若仍报错，手动 `set TCL_LIBRARY=`（Windows）或 `unset TCL_LIBRARY TK_LIBRARY`（Linux/macOS）后再运行 |
| 备用源解析为 0 条 | 500 页面结构变化或编码异常；改用官方接口或手动录入 |
| 图表字体/显示异常 | 图表已改为纯 Tkinter Canvas 手绘，无需 matplotlib；中文显示依赖系统字体（宋体/Consolas），若为方框请确认系统字体存在 |
| 生成提示「仅生成 N 组」 | 过滤条件过严/互相冲突；放宽和值、奇偶、三区、连号、重号限制 |
| 找不到生成的数据库 | 查看 `data/generated/`；打包后数据目录在 EXE 同级而非源码目录 |
| 打包后 `DLL load failed` | Polars 原生依赖未收集；用 Nuitka `--include-package=polars` 或 PyInstaller `--collect-all polars` |
| 数据库被占用 | 程序运行时勿删除/覆盖 `.db`/`-wal`/`-shm`；关闭程序后再复制 |

---

## 打包发布（可选）

Nuitka（推荐）：

```bash
python -m pip install nuitka ordered-set zstandard
python -m nuitka \
  --standalone \
  --windows-console-mode=disable \
  --enable-plugin=tk-inter \
  --include-package=polars \
  --include-package=matplotlib \
  --include-package=requests \
  --include-data-dir=config.py=. \
  --output-filename=SSQAnalyzer.exe \
  run.py
```

PyInstaller（备选）：

```bash
pyinstaller -F -w -n SSQAnalyzer run.py \
  --collect-all polars \
  --collect-all matplotlib \
  --collect-submodules requests
```

> 打包后 `config.py` 的 `sys.frozen` 分支会把数据目录定位到 EXE 同级，`data/`、`logs/` 自动创建在 EXE 旁。

---

*彩票开奖随机，请理性购彩。本工具仅供 Python 桌面开发学习与数据可视化使用。*
