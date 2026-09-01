# -*- coding: utf-8 -*-
"""探查批量制函: 确定后的表单(Excel模板下载/上传/字段)"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

from playwright.sync_api import sync_playwright

DATA = BASE / "data"
LOG = DATA / "recon" / "batch_form.log"
OUT = DATA / "recon" / "batch_form.json"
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


def click_text(page, text):
    try:
        locs = page.locator(f"text='{text}'")
        n = locs.count()
        for i in range(n):
            try:
                loc = locs.nth(i)
                if loc.is_visible(timeout=1000):
                    loc.click()
                    return True
            except Exception:
                continue
    except Exception:
        pass
    return False


def main():
    result = {}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False,
                args=["--disable-blink-features=AutomationControlled", "--window-size=1600,900"])
            ctx = browser.new_context(storage_state=str(SESSION_FILE), viewport={"width": 1600, "height": 900})
            page = ctx.new_page()
            page.set_default_timeout(15000)
            page.goto(SITE + "#/confirm/list", wait_until="domcontentloaded")
            time.sleep(8)
            dismiss(page)
            result["url"] = page.url
            # 点批量制函
            if not click_text(page, "批量制函"):
                result["err"] = "未找到批量制函"
                browser.close()
                _save(result)
                return
            time.sleep(3)
            dismiss(page)
            # dump 说明弹窗
            result["note_dialog"] = []
            for el in page.query_selector_all(".el-dialog"):
                try:
                    t = el.inner_text()[:600]
                    if t.strip():
                        result["note_dialog"].append(t)
                except Exception:
                    pass
            # 点确定
            if not (click_text(page, "确 定") or click_text(page, "确定")):
                result["err"] = "未找到确定"
                browser.close()
                _save(result)
                return
            time.sleep(4)
            dismiss(page)
            # dump 表单
            result["after_ok_url"] = page.url
            result["buttons"] = [t.strip() for t in page.eval_on_selector_all(
                "button,.el-button", "els => els.map(e => e.innerText)") if t and t.strip()]
            result["inputs"] = []
            for el in page.query_selector_all("input,textarea,select"):
                try:
                    t = el.get_attribute("type") or el.tag_name
                    ph = el.get_attribute("placeholder") or ""
                    result["inputs"].append({"type": t, "ph": ph})
                except Exception:
                    pass
            result["file_inputs"] = [el.get_attribute("accept") for el in page.query_selector_all("input[type=file]")]
            result["download_links"] = []
            for el in page.query_selector_all("a[href],a[download],.el-button:has-text('模板'),.el-button:has-text('下载')"):
                try:
                    h = el.get_attribute("href") or ""
                    result["download_links"].append({"t": el.inner_text().strip()[:40], "h": h[:200]})
                except Exception:
                    pass
            result["dialogs"] = []
            for el in page.query_selector_all(".el-dialog, .el-drawer"):
                try:
                    t = el.inner_text()[:1000]
                    if t.strip():
                        result["dialogs"].append(t)
                except Exception:
                    pass
            result["body"] = page.inner_text("body")[:3000]
            page.screenshot(path=str(DATA / "recon" / "batch_form.png"))
            log(f"批量制函表单探查完成 url={result['after_ok_url']}")
            browser.close()
    except Exception as e:
        result["err"] = f"{type(e).__name__}: {e}"
    _save(result)


def _save(r):
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=2)
    log(f"结果 -> {OUT}")


if __name__ == "__main__":
    main()
