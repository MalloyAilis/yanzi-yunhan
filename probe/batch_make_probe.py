# -*- coding: utf-8 -*-
"""探查批量制函弹窗: 是否Excel模板下载+上传, 以及保存按钮"""
import json
import re
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "recon" / "batch_make.json"
LOG = DATA / "recon" / "batch_make.log"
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
            browser = p.chromium.launch(headless=False, args=["--disable-blink-features=AutomationControlled"])
            ctx = browser.new_context(storage_state=str(SESSION_FILE), viewport={"width": 1600, "height": 900})
            page = ctx.new_page()
            page.set_default_timeout(15000)
            page.goto(SITE + "#/confirm/list", wait_until="domcontentloaded")
            time.sleep(6)
            dismiss(page)
            result["url"] = page.url
            # 点击批量制函
            try:
                page.locator("text=批量制函").first.click()
                time.sleep(3)
            except Exception as e:
                result["click_err"] = f"{type(e).__name__}: {e}"
            dismiss(page)
            # 抓弹窗/全页结构
            result["dialogs"] = []
            for sel in (".el-dialog", ".el-drawer"):
                try:
                    for el in page.query_selector_all(sel):
                        try:
                            result["dialogs"].append(el.inner_text()[:3000])
                        except Exception:
                            pass
                except Exception:
                    pass
            # 文件上传控件
            result["file_inputs"] = []
            for el in page.query_selector_all("input[type=file]"):
                try:
                    result["file_inputs"].append({"accept": el.get_attribute("accept"), "name": el.get_attribute("name")})
                except Exception:
                    pass
            # 模板下载链接
            result["download_links"] = []
            for el in page.query_selector_all("a[href],a[download]"):
                try:
                    t = el.inner_text().strip()
                    h = el.get_attribute("href") or ""
                    if t or h:
                        result["download_links"].append({"text": t[:50], "href": h[:200]})
                except Exception:
                    pass
            result["buttons"] = [t.strip() for t in page.eval_on_selector_all(
                "button,.el-button", "els => els.map(e => e.innerText)") if t and t.strip()]
            result["body"] = page.inner_text("body")[:2500]
            page.screenshot(path=str(DATA / "recon" / "batch_make_dialog.png"))
            log(f"批量制函弹窗探查完成: buttons={result['buttons']}")
            browser.close()
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    log(f"结果 -> {OUT}")


if __name__ == "__main__":
    main()
