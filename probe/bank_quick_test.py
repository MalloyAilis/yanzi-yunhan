# -*- coding: utf-8 -*-
"""快速验证: 只抓前3条银行的业务规则"""
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

from core import scraper, config
from playwright.sync_api import sync_playwright

DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
SITE = "https://bpbc.china-cba.net/"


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
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, args=["--disable-blink-features=AutomationControlled"])
        ctx = browser.new_context(storage_state=str(SESSION_FILE), viewport={"width": 1600, "height": 900})
        page = ctx.new_page()
        page.set_default_timeout(15000)
        page.goto(SITE + "#/login", wait_until="domcontentloaded")
        time.sleep(3)
        if "#/login" in page.url:
            print("需要登录: 请在浏览器登录")
            deadline = time.time() + 5 * 60
            while time.time() < deadline:
                dismiss(page)
                if "#/login" not in page.url:
                    break
                time.sleep(2)
        print("登录OK:", page.url)
        ctx.storage_state(path=str(SESSION_FILE))
        time.sleep(3)
        dismiss(page)
        out = scraper.scrape_bank_info(page, max_rows=3)
        print("输出:", out)
        browser.close()


if __name__ == "__main__":
    main()
