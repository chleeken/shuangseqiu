# app/utils/dialog.py
# -*- coding: utf-8 -*-
import tkinter as tk
from tkinter import messagebox

from config import FONT_UI


def auto_close_tip(parent: tk.Misc, title: str, message: str,
                   kind: str = "info", duration: int = 1000) -> None:
    """非错误提示：duration 毫秒后自动关闭。"""
    top = tk.Toplevel(parent)
    top.title(title)
    top.transient(parent)
    top.resizable(False, False)
    top.configure(padx=24, pady=18)

    color = {"info": "#1f6feb", "success": "#1a7f37",
             "warning": "#9a6700"}.get(kind, "#1f6feb")
    tk.Label(top, text=message, font=FONT_UI, fg=color,
             wraplength=420, justify="left").pack()

    top.update_idletasks()
    x = parent.winfo_rootx() + (parent.winfo_width() - top.winfo_width()) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - top.winfo_height()) // 2
    top.geometry(f"+{max(x, 0)}+{max(y, 0)}")
    top.after(duration, top.destroy)


def error_dialog(parent: tk.Misc, title: str, message: str) -> None:
    """错误弹窗：不自动关闭，等待用户手动确认。"""
    messagebox.showerror(title, message, parent=parent)
