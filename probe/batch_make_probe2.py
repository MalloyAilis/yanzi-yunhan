# -*- coding: utf-8 -*-
"""探查批量制函: 点确定后出现什么(模板下载/表单)"""
import json
import re
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "recon" / "batch_make2.json"
LOG = DATA / "recon" / "batch_make2.log"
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
            # 批量制函 -> 确定
            try:
                page.locator("text=批量制函").first.click(); time.sleep(2)
                dismiss(page)
                page.locator("button:text('确定')").first.click(); time.sleep(4)
            except Exception as e:
                result["click_err"] = f"{type(e).__name__}: {e}"
            dismiss(page)
            result["url"] = page.url
            result["buttons"] = [t.strip() for t in page.eval_on_selector_all(
                "button,.el-button", "els => els.map(e => e.innerText)") if t and t.strip()]
            result["inputs"] = []
            for el in page.query_selector_all("input,textarea"):
                try:
                    t = el.get_attribute("type") or ""
                    ph = el.get_attribute("placeholder") or ""
                    lbl = el.evaluate("e => { const l=e.closest('.el-form-item'); return l ? (l.querySelector('.el-form-item__label')||{}).innerText||'' : ''; }")
                    result["inputs"].append({"type": t, "placeholder": ph, "label": (lbl or "").strip()})
                except Exception:
                    pass
            result["radios"] = []
            for el in page.query_selector_all("input[type=radio]"):
                try:
                    lbl = el.evaluate("e => (e.closest('label')||{}).innerText || ''")
                    result["radios"].append((lbl or "").strip()[:60])
                except Exception:
                    pass
            result["file_inputs"] = []
            for el in page.query_selector_all("input[type=file]"):
                try:
                    result["file_inputs"].append(el.get_attribute("accept") or "")
                except Exception:
                    pass
            result["links"] = []
            for el in page.query_selector_all("a[href]"):
                try:
                    h = el.get_attribute("href") or ""
                    if h and "javascript" not in h:
                        result["links"].append({"t": el.inner_text().strip()[:40], "h": h[:150]})
                except Exception:
                    pass
            result["body"] = page.inner_text("body")[:3000]
            page.screenshot(path=str(DATA / "recon" / "batch_make_after_ok.png"))
            log(f"批量制函->确定后: url={result['url']} buttons={result['buttons'][:20]}")
            browser.close()
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    log(f"结果 -> {OUT}")


if __name__ == "__main__":
    main()
