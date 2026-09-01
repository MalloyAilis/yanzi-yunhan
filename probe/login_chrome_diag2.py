# -*- coding: utf-8 -*-
"""Chrome 登录诊断 v2: 监听新窗口/新标签页, 确认微信登录是否开新窗口"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
LOG = DATA / "login_chrome_diag2.log"
SITE = "https://bpbc.china-cba.net/"
LOGIN_URL = SITE + "#/login"

sys.path.insert(0, str(BASE))
from core import config, browser


def log(msg):
    line = f"[{datetime.now():%H:%M:%S}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def main():
    result = {"generated_at": datetime.now().isoformat(), "pages": []}
    try:
        with sync_playwright() as p:
            browser_p = p.chromium.launch(headless=False, channel="chrome",
                args=["--disable-blink-features=AutomationControlled", "--window-size=1400,880"])
            state = str(config.SESSION_FILE) if config.SESSION_FILE.exists() else None
            ctx = browser_p.new_context(storage_state=state,
                viewport={"width": 1400, "height": 880})

            all_pages = []

            def on_page(pg):
                all_pages.append(pg)
                log(f"[新页面] url={pg.url[:90]}")
                pg.on("framenavigated",
                      lambda f, _p=pg: log(f"[页面导航] {_p.url[:90]}"))

            ctx.on("page", on_page)

            page = ctx.new_page()
            all_pages.append(page)
            page.set_default_timeout(15000)
            page.on("framenavigated", lambda f: log(f"[导航] {page.url[:90]}"))

            page.goto(LOGIN_URL, wait_until="domcontentloaded")
            time.sleep(3)
            log("登录页打开: " + page.url)

            deadline = time.time() + 300
            ticks = 0
            while time.time() < deadline:
                ticks += 1
                # 检查所有页面是否有已登录的
                for i, pg in enumerate(all_pages):
                    try:
                        url = pg.url
                        logged = ("#/login" not in url) and url.startswith(SITE)
                        if logged:
                            log(f">>> 页面{i} 已登录: {url[:90]}")
                            ctx.storage_state(path=str(SESSION_FILE))
                            log(f">>> session_status: {browser.session_status()}")
                            result["saved"] = True
                            result["url"] = url
                            browser_p.close()
                            _save(result)
                            return
                    except Exception:
                        pass
                if ticks % 5 == 1:
                    urls = []
                    for pg in all_pages:
                        try:
                            urls.append(pg.url[:60])
                        except Exception:
                            urls.append("ERR")
                    log(f"tick{ticks}: 页面数={len(all_pages)} | urls={urls}")
                time.sleep(2)

            result["saved"] = False
            result["page_count"] = len(all_pages)
            result["urls"] = [pg.url for pg in all_pages]
            log(f"超时, 页面数={len(all_pages)}")
            browser_p.close()
    except Exception as e:
        result["err"] = f"{type(e).__name__}: {e}"
        log(f"异常: {result['err']}")
    _save(result)


def _save(r):
    with open(DATA / "login_chrome_diag2_result.json", "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=2)
    log("完成")


if __name__ == "__main__":
    main()