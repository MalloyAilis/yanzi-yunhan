# -*- coding: utf-8 -*-
"""dump fixed-right 表格结构: 行数与查看按钮"""
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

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
            print("请登录...")
            deadline = time.time() + 5 * 60
            while time.time() < deadline:
                dismiss(page)
                if "#/login" not in page.url:
                    break
                time.sleep(2)
        print("登录OK")
        ctx.storage_state(path=str(SESSION_FILE))
        time.sleep(3)
        dismiss(page)
        page.goto(SITE + "#/informationZone/bankInfo", wait_until="domcontentloaded")
        time.sleep(5)

        # 主表行数 vs fixed-right 行数
        main_n = page.locator(".el-table__body-wrapper tbody tr").count()
        fr_n = page.locator(".el-table__fixed-right .el-table__body-wrapper tbody tr").count()
        print(f"主表行数: {main_n}, fixed-right行数: {fr_n}")

        # fixed-right 第一行 outerHTML
        fr1 = page.locator(".el-table__fixed-right .el-table__body-wrapper tbody tr").first
        if fr1.count() > 0:
            html = fr1.evaluate("e => e.outerHTML")
            print(f"fixed-right第一行HTML: {html[:800]}")

        # 全局查看按钮数
        vn = page.locator(".el-table__fixed-right span:text('查看'), .el-table__fixed-right a:text('查看')").count()
        print(f"fixed-right查看按钮数: {vn}")

        # 尝试第0个查看按钮, 点击后记录URL
        try:
            view0 = page.locator(".el-table__fixed-right span:text('查看'), .el-table__fixed-right a:text('查看')").nth(0)
            view0.click(timeout=5000)
            time.sleep(3)
            print(f"点击后URL: {page.url}")
            body = page.inner_text("body")[:400]
            print(f"详情页body: {body[:200]!r}")
        except Exception as e:
            print(f"点击查看失败: {e}")

        browser.close()


if __name__ == "__main__":
    main()
