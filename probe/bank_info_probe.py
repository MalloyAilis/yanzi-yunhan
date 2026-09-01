# -*- coding: utf-8 -*-
"""探查银行信息页结构：表格行数 + 翻页按钮 + 查看弹窗"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

from playwright.sync_api import sync_playwright

DATA = BASE / "data"
LOG = DATA / "recon" / "bank_info_probe.log"
OUT = DATA / "recon" / "bank_info_probe.json"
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
            # 表格行数
            try:
                trs = page.eval_on_selector_all(".el-table__body-wrapper tbody tr", "els => els.length")
                result["表格行数"] = trs
                log(f"表格行数：{trs}")
            except Exception as e:
                result["表格行数_err"] = str(e)
            # 翻页按钮
            try:
                pager = page.locator(".el-pagination").first
                result["翻页按钮"] = pager.inner_text() if pager.count() > 0 else "无"
                log(f"翻页按钮：{result['翻页按钮']}")
                # 下一页按钮
                next_btn = page.locator("text='下一页'").first
                result["下一页"] = "存在" if next_btn.count() > 0 else "不存在"
                log(f"下一页：{result['下一页']}")
            except Exception as e:
                result["翻页_err"] = str(e)
            # 第一条的「查看」按钮
            try:
                view_btn = page.locator("text='查看'").first
                result["查看按钮"] = "存在" if view_btn.count() > 0 else "不存在"
                log(f"查看按钮：{result['查看按钮']}")
                if view_btn.count() > 0 and view_btn.is_visible(timeout=2000):
                    view_btn.click()
                    time.sleep(3)
                    # 弹窗结构
                    result["弹窗"] = []
                    for sel in (".el-dialog", ".el-drawer", ".el-message-box"):
                        for el in page.query_selector_all(sel):
                            try:
                                if el.is_visible():
                                    result["弹窗"].append({"sel": sel, "text": el.inner_text()[:1000]})
                            except Exception:
                                pass
                    log(f"弹窗：{result['弹窗']}")
                    # 截图
                    page.screenshot(path=str(DATA / "recon" / "bank_view_popup.png"))
                    # 关弹窗
                    try:
                        page.locator("text='关闭'").first.click()
                    except Exception:
                        page.keyboard.press("Escape")
                    time.sleep(1)
            except Exception as e:
                result["查看_err"] = str(e)
            page.screenshot(path=str(DATA / "recon" / "bank_info_page.png"))
            browser.close()
    except Exception as e:
        result["err"] = f"{type(e).__name__}: {e}"
        log(f"异常：{result['err']}")
    _save(result)


def _save(r):
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=2)
    log(f"结果 -> {OUT}")


if __name__ == "__main__":
    main()
