# -*- coding: utf-8 -*-
"""Chrome 登录诊断: 用 channel=chrome 完整走登录流程, dump URL/判定全过程"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
LOG = DATA / "login_chrome_diag.log"
SITE = "https://bpbc.china-cba.net/"
LOGIN_URL = SITE + "#/login"

sys.path.insert(0, str(BASE))
from core import config, browser


def log(msg):
    line = f"[{datetime.now():%H:%M:%S}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def dismiss(page):
    for _ in range(6):
        try:
            if page.locator("text=已阅读并同意").first.is_visible(timeout=1000):
                page.locator("text=已阅读并同意").first.click(); time.sleep(1.5); continue
            if page.locator("button:text('下一步')").first.is_visible(timeout=1000):
                page.locator("button:text('下一步')").first.click(); time.sleep(1.5); continue
            if page.locator("button:text('关闭')").first.is_visible(timeout=1000):
                page.locator("button:text('关闭')").first.click(); time.sleep(1.5); continue
        except Exception:
            pass
        break


def main():
    result = {"generated_at": datetime.now().isoformat(), "url_trace": []}
    try:
        with sync_playwright() as p:
            browser_p = p.chromium.launch(headless=False, channel="chrome",
                args=["--disable-blink-features=AutomationControlled", "--window-size=1400,880"])
            state = str(config.SESSION_FILE) if config.SESSION_FILE.exists() else None
            ctx = browser_p.new_context(storage_state=state,
                viewport={"width": 1400, "height": 880})
            page = ctx.new_page()
            page.set_default_timeout(15000)

            # 监听 URL 变化
            page.on("framenavigated", lambda f: log(f"navigate: {f.url[:90]}"))

            page.goto(LOGIN_URL, wait_until="domcontentloaded")
            time.sleep(3)
            dismiss(page)
            log("登录页打开: " + page.url)
            # 登录页是否正常渲染（有无登录按钮/微信登录入口）
            try:
                body = page.inner_text("body")[:300]
                log("登录页文本(前300): " + body.replace("\n", " | "))
            except Exception as e:
                log(f"读登录页失败: {e}")

            deadline = time.time() + 300
            ticks = 0
            while time.time() < deadline:
                ticks += 1
                try:
                    url = page.url
                except Exception as e:
                    url = f"ERR:{e}"
                logged = None
                try:
                    logged = browser.is_logged_in(page)
                except Exception as e:
                    logged = f"ERR:{type(e).__name__}"
                if ticks % 5 == 1 or (logged is True):
                    log(f"tick{ticks}: url={url[:80]} | is_logged_in={logged}")
                if logged is True:
                    log(">>> 判定已登录, 保存会话")
                    ctx.storage_state(path=str(SESSION_FILE))
                    log(f">>> session_status: {browser.session_status()}")
                    result["saved"] = True
                    result["url"] = url
                    browser_p.close()
                    _save(result)
                    return
                time.sleep(2)

            result["saved"] = False
            result["last_url"] = page.url
            log(f"超时未登录, 最后 URL: {page.url}")
            browser_p.close()
    except Exception as e:
        result["err"] = f"{type(e).__name__}: {e}"
        log(f"异常: {result['err']}")
    _save(result)


def _save(r):
    with open(DATA / "login_chrome_diag_result.json", "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=2)
    log("完成")


if __name__ == "__main__":
    main()