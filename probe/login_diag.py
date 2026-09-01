# -*- coding: utf-8 -*-
"""登录诊断: 完全复刻 GUI on_login 路径, 逐次打印 URL/判定, 定位保存失败原因"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
LOG = DATA / "login_diag.log"
SITE = "https://bpbc.china-cba.net/"
LOGIN_URL = SITE + "#/login"

sys.path.insert(0, str(BASE))
from core import browser, config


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
    result = {"generated_at": datetime.now().isoformat()}
    try:
        with sync_playwright() as p:
            browser_p = p.chromium.launch(headless=False,
                args=["--disable-blink-features=AutomationControlled", "--window-size=1400,880"])
            # 复刻 GUI: open_browser(storage_state=None) 的行为
            state = str(config.SESSION_FILE) if config.SESSION_FILE.exists() else None
            log(f"open_browser 使用的 storage_state: {state} (session.json 存在={config.SESSION_FILE.exists()})")
            ctx = browser_p.new_context(
                storage_state=state,
                viewport={"width": 1400, "height": 880})
            page = ctx.new_page()
            page.set_default_timeout(15000)

            # 复刻 GUI: browser.goto(LOGIN_URL, wait=3)
            page.goto(LOGIN_URL, wait_until="domcontentloaded")
            time.sleep(3)
            dismiss(page)
            log("已 goto 登录页, 当前 URL: " + page.url)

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
                # 尝试读 token 长度
                tok_len = None
                try:
                    t = page.evaluate("() => localStorage.getItem('token')")
                    tok_len = len(t) if t else 0
                except Exception as e:
                    tok_len = f"ERR:{type(e).__name__}"
                if ticks % 5 == 1 or (logged is True):
                    log(f"tick{ticks}: url={url[:70]} | is_logged_in={logged} | token_len={tok_len}")
                if logged is True:
                    log(">>> 判定已登录, 保存会话")
                    ctx.storage_state(path=str(SESSION_FILE))
                    st = browser.session_status()
                    log(f">>> session_status: {st}")
                    result["saved"] = True
                    result["url"] = url
                    result["session_status"] = st
                    browser_p.close()
                    _save(result)
                    return
                time.sleep(2)

            result["saved"] = False
            result["last_url"] = page.url
            result["ticks"] = ticks
            log(f"超时未登录, 最后 URL: {page.url}, ticks={ticks}")
            browser_p.close()
    except Exception as e:
        result["err"] = f"{type(e).__name__}: {e}"
        log(f"异常: {result['err']}")
    _save(result)


def _save(r):
    with open(DATA / "login_diag_result.json", "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=2)
    log("完成 -> " + str(DATA / "login_diag_result.json"))


if __name__ == "__main__":
    main()