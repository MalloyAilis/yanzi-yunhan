# -*- coding: utf-8 -*-
"""正式启动 GUI 并记录日志（替代直接 pythonw app.py，排查启动即退出）"""
import sys
import traceback
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
LOG = Path(r"C:\Users\Ailis\bpbc-tool\data\gui_launch.log")

def w(msg):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"[{__import__('datetime').datetime.now():%H:%M:%S}] {msg}\n")

try:
    w("===== 正式GUI启动 =====")
    import tkinter as tk
    from gui.app import App
    root = tk.Tk()
    root.title("函证批量工具")
    root.geometry("700x520")
    App(root)
    w("初始化完成, 进入 mainloop")
    root.mainloop()
    w("mainloop 退出")
except Exception as e:
    w(f"异常: {type(e).__name__}: {e}")
    w(traceback.format_exc())
