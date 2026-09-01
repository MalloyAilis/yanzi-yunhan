# -*- coding: utf-8 -*-
"""精确复刻 GUI on_login 线程模型: daemon 子线程 + 干净会话 + goto 登录页"""
import sys
import time
import traceback
import threading
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
LOG = Path(r"C:\Users\Ailis\bpbc-tool\data\login_thread_diag.log")

from core import browser, config


def w(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def worker():
    try:
        w("子线程开始, 干净会话打开浏览器...")
        with browser.open_browser(storage_state=None, use_saved_session=False) as (page, ctx):
            browser.goto(page, config.LOGIN_URL, wait=3)
            w(f"登录页打开: {page.url}")
            for i in range(4):
                time.sleep(2)
                w(f"窗口保持 {2*(i+1)}s OK")
            w("测试完成")
    except Exception as e:
        w(f"异常: {type(e).__name__}: {str(e)[:300]}")
        traceback.print_exc()


if __name__ == "__main__":
    t = threading.Thread(target=worker, daemon=True)
    t.start()
    time.sleep(12)
    w("主线程等待结束, 子线程存活: " + str(t.is_alive()))
    print("DONE")
