# -*- coding: utf-8 -*-
"""银行信息抓取测试（翻页 + 逐条查看业务规则）"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

from playwright.sync_api import sync_playwright
from core import scraper

DATA = BASE / "data"
LOG = DATA / "bank_scraper.log"
RESULT = DATA / "bank_scraper_result.json"
SESSION_FILE = DATA / "session.json"
SITE = "https://bpbc.china-cba.net/"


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
    result = {}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False,
                args=["--disable-blink-features=AutomationControlled", "--window-size=1600,900"])
            ctx = browser.new_context(storage_state=str(SESSION_FILE), viewport={"width": 1600, "height": 900})
            page = ctx.new_page()
            page.set_default_timeout(15000)
            page.goto(SITE + "#/login", wait_until="domcontentloaded")
            time.sleep(3)
            # 检查是否已登录（会话有效则直达首页）
            if "#/login" in page.url:
                log("== 请登录 ==")
                deadline = time.time() + 8 * 60
                while time.time() < deadline:
                    dismiss(page)
                    if "#/login" not in page.url:
                        break
                    time.sleep(2)
                else:
                    result["err"] = "登录超时"
                    browser.close()
                    _save(result)
                    return
            log(f"登录成功 {page.url}")
            ctx.storage_state(path=str(SESSION_FILE))
            time.sleep(3)
            dismiss(page)
            time.sleep(2)
            # 抓取银行信息
            log("开始抓取银行信息（翻页 + 逐条查看业务规则）...")
            out = scraper.scrape_bank_info(page)
            log(f"抓取完成 -> {out}")
            result["output"] = out
            browser.close()
    except Exception as e:
        result["err"] = f"{type(e).__name__}: {e}"
        log(f"异常: {result['err']}")
    _save(result)


def _save(r):
    with open(RESULT, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=2)
    log(f"结果 -> {RESULT}")


if __name__ == "__main__":
    main()
