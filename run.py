# run.py
# -*- coding: utf-8 -*-
"""双色球生成工具统一启动入口。

开发态：python run.py
打包后：直接运行 EXE（Nuitka/PyInstaller 均会把本文件作为入口）。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _ensure_import_path() -> None:
    """开发态把项目根目录加入 sys.path；打包后通常无需处理。"""
    if not getattr(sys, "frozen", False):
        root = Path(__file__).resolve().parent
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))


def _clean_tcl_env() -> None:
    """清除继承的 Nuitka onefile 临时目录污染 Tcl/Tk。

    背景：父进程被 Nuitka 打包为 onefile 时，会在
    C:\\Users\\<user>\\AppData\\Local\\Temp\\onefile_<pid>_<xxx>_...\\
    解压 Tcl/Tk 库，并设置 TCL_LIBRARY/TK_LIBRARY 指向该临时目录。
    子进程若继承这两个变量，且临时目录残留的是不同版本 Tcl
    （如 8.6.15 而当前 Python 需 8.6.12），tkinter 启动时会报
    "version conflict for package Tcl" 或 "Can't find a usable init.tcl"。

    处理：直接删除这两个环境变量，让 _tkinter.pyd 回退到 Python 安装
    目录自带的 Tcl/Tk 库（如 F:\\Python\\tcl\\tcl8.6）。onefile 临时目录
    通常已被清理或版本不匹配，故一律删除，避免被过期/污染值影响。
    """
    for var in ("TCL_LIBRARY", "TK_LIBRARY"):
        os.environ.pop(var, None)


def main() -> int:
    _ensure_import_path()
    _clean_tcl_env()
    try:
        from app.ui.main_window import MainWindow
    except Exception as exc:  # 导入失败时给出可读错误，而不是静默闪退
        import traceback
        traceback.print_exc()
        try:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(
                "启动失败",
                f"模块导入失败：{exc}\n请检查依赖是否安装完整。"
            )
        except Exception:
            pass
        return 1

    app = MainWindow()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
