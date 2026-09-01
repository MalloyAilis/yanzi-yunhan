# -*- coding: utf-8 -*-
"""登录检测诊断: daemon线程 + 干净会话 + 轮询, 记录扫码登录后URL变化全过程"""
import sys
import time
import traceback
import threading
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
LOG = Path(r"C:\Users\Ailis\bpbc-tool\data\login_detect_diag.log")

from core import browser, config


def w(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def worker():
    try:
        w("打开浏览器(干净会话)…")
        with browser.open_browser(storage_state=None, use_saved_session=False) as (page, ctx):
            browser.goto(page, config.LOGIN_URL, wait=3)
            w("请在浏览器中扫码登录 | url=" + page.url)
            deadline = time.time() + 300
            ticks = 0
            last_url = page.url
            while time.time() < deadline:
                ticks += 1
                try:
                    url = page.url
                    logged = browser.is_logged_in(page)
                    tok = page.evaluate("() => (localStorage.getItem('token')||'')").strip()
                except Exception as e:
                    w(f"tick{ticks} 异常: {type(e).__name__}: {str(e)[:150]}")
                    time.sleep(2)
                    continue
                if url != last_url:
                    w(f"URL变化 -> {url[:80]} | is_logged_in={logged} | token_len={len(tok)}")
                    last_url = url
                if logged:
                    w(f">>> 判定已登录, 保存会话")
                    ctx.storage_state(path=str(config.SESSION_FILE))
                    w(f">>> session_status: {browser.session_status()}")
                    return
                time.sleep(2)
            w("登录等待超时")
    except Exception as e:
        w(f"外层异常: {type(e).__name__}: {str(e)[:300]}")
        traceback.print_exc()


if __name__ == "__main__":
    t = threading.Thread(target=worker, daemon=True)
    t.start()
    time.sleep(320)
    w("主线程观察结束, 子线程存活: " + str(t.is_alive()))
    print("DONE")
