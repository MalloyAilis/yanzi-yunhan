# -*- coding: utf-8 -*-
"""探查v2: 翻页页码点击 + 查看按钮跳转后的业务规则位置"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

from playwright.sync_api import sync_playwright

DATA = BASE / "data"
LOG = DATA / "recon" / "bank_info_probe2.log"
OUT = DATA / "recon" / "bank_info_probe2.json"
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
            browser = p.chromium.launch(headless=False, args=["--disable-blink-features=AutomationControlled", "--window-size=1600,900"])
            ctx = browser.new_context(storage_state=str(SESSION_FILE), viewport={"width": 1600, "height": 900})
            page = ctx.new_page()
            page.set_default_timeout(15000)
            page.goto(SITE + "#/login", wait_until="domcontentloaded")
            time.sleep(3)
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
            # 银行信息页
            page.goto(SITE + "#/informationZone/bankInfo", wait_until="domcontentloaded")
            time.sleep(5)

            # 1) 翻页: 点第2页页码
            try:
                pager = page.locator(".el-pagination li").all()
                log(f"页码元素数: {len(pager)}")
                for i, li in enumerate(pager[:10]):
                    try:
                        t = li.inner_text().strip()
                        log(f"  页码[{i}]: {t!r}")
                    except Exception:
                        pass
                # 点第2页
                p2 = page.locator(".el-pagination li:has-text('2')").first
                if p2.count() > 0:
                    p2.click()
                    time.sleep(3)
                    # 检查第一行银行是否变化
                    row1 = page.eval_on_selector_all(".el-table__body-wrapper tbody tr", "els => els.map(e => e.innerText.trim())")[0] if page.eval_on_selector_all(".el-table__body-wrapper tbody tr", "els => els.length") > 0 else ""
                    result["第2页第一行"] = row1[:60]
                    log(f"第2页第一行: {row1[:60]!r}")
            except Exception as e:
                result["翻页_err"] = str(e)
                log(f"翻页异常: {e}")

            # 2) 回第1页, 点第一条查看
            try:
                p1 = page.locator(".el-pagination li:has-text('1')").first
                if p1.count() > 0:
                    p1.click(); time.sleep(3)
            except Exception:
                pass
            try:
                view_btn = page.locator("text='查看'").first
                log(f"查看按钮可见: {view_btn.is_visible(timeout=2000)}")
                view_btn.click()
                time.sleep(4)
                result["查看后URL"] = page.url
                log(f"查看后URL: {page.url}")
                # 页面文本(找业务规则)
                body = page.inner_text("body")[:4000]
                result["查看后页面文本"] = body
                log(f"查看后页面前200: {body[:200]!r}")
                page.screenshot(path=str(DATA / "recon" / "bank_view_detail.png"))
            except Exception as e:
                result["查看_err"] = str(e)
                log(f"查看异常: {e}")
            browser.close()
    except Exception as e:
        result["err"] = f"{type(e).__name__}: {e}"
        log(f"异常: {result['err']}")
    _save(result)


def _save(r):
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=2)
    log(f"结果 -> {OUT}")


if __name__ == "__main__":
    main()
