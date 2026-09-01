# -*- coding: utf-8 -*-
"""完整复刻 GUI on_login: daemon线程 + 干净会话 + goto + is_logged_in轮询(详细日志)"""
import sys
import time
import traceback
import threading
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
LOG = Path(r"C:\Users\Ailis\bpbc-tool\data\login_full_diag.log")

from core import browser, config


def w(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def worker():
    try:
        w("打开浏览器…")
        with browser.open_browser(storage_state=None, use_saved_session=False) as (page, ctx):
            browser.goto(page, config.LOGIN_URL, wait=3)
            w("请在浏览器中登录 | url=" + page.url)
            deadline = time.time() + 120
            ticks = 0
            while time.time() < deadline:
                ticks += 1
                try:
                    url = page.url
                    logged = browser.is_logged_in(page)
                except Exception as e:
                    w(f"tick{ticks} 轮询异常: {type(e).__name__}: {str(e)[:200]}")
                    raise
                if ticks % 3 == 1:
                    w(f"tick{ticks}: url={url[:70]} | is_logged_in={logged}")
                if logged:
                    w("检测到登录, 保存会话…")
                    ctx.storage_state(path=str(config.SESSION_FILE))
                    w("会话已保存")
                    return
                time.sleep(2)
            w("登录等待超时")
    except Exception as e:
        w(f"异常: {type(e).__name__}: {str(e)[:300]}")
        traceback.print_exc()


if __name__ == "__main__":
    t = threading.Thread(target=worker, daemon=True)
    t.start()
    time.sleep(75)  # 观察 75 秒
    w("主线程观察结束, 子线程存活: " + str(t.is_alive()))
    print("DONE")
