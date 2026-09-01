# -*- coding: utf-8 -*-
"""探查银行信息表格结构: fixed-right列 + 查看按钮位置"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

from playwright.sync_api import sync_playwright

DATA = BASE / "data"
LOG = DATA / "recon" / "bank_table_probe.log"
OUT = DATA / "recon" / "bank_table_probe.json"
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
            page.goto(SITE + "#/informationZone/bankInfo", wait_until="domcontentloaded")
            time.sleep(5)
            # 表格结构
            result["has_fixed_right"] = page.locator(".el-table__fixed-right").count() > 0
            result["has_fixed"] = page.locator(".el-table__fixed").count() > 0
            log(f"fixed-right: {result['has_fixed_right']}, fixed: {result['has_fixed']}")
            # 主表格第一行内容
            main_tr = page.locator(".el-table__body-wrapper tbody tr").first
            result["主表第一行"] = main_tr.inner_text()[:100] if main_tr.count() > 0 else "无"
            log(f"主表第一行: {result['主表第一行']!r}")
            # fixed-right 第一行内容
            fr_tr = page.locator(".el-table__fixed-right .el-table__body-wrapper tbody tr").first
            result["fixed_right第一行"] = fr_tr.inner_text()[:100] if fr_tr.count() > 0 else "无"
            log(f"fixed-right第一行: {result['fixed_right第一行']!r}")
            # 查看按钮在fixed-right里?
            fr_view = page.locator(".el-table__fixed-right span:text('查看'), .el-table__fixed-right a:text('查看')").first
            result["fixed_right查看"] = fr_view.count() > 0
            log(f"fixed-right查看按钮: {result['fixed_right查看']}")
            # 尝试点 fixed-right 的查看
            if result["fixed_right查看"]:
                try:
                    fr_view.click(timeout=5000)
                    time.sleep(3)
                    result["点击后URL"] = page.url
                    log(f"点击后URL: {page.url}")
                    # 抓弹窗/详情
                    for sel in (".el-dialog", ".el-drawer"):
                        el = page.locator(f"{sel}:visible").first
                        if el.count() > 0:
                            result["弹窗文本"] = el.inner_text()[:500]
                            log(f"弹窗: {result['弹窗文本'][:100]!r}")
                            break
                    result["点击后body"] = page.inner_text("body")[:500]
                    page.screenshot(path=str(DATA / "recon" / "bank_view_after.png"))
                except Exception as e:
                    result["点击_err"] = str(e)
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
