# -*- coding: utf-8 -*-
"""一次登录全功能测试: 发函(保存) + 回函查询 + 信息抓取"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

from playwright.sync_api import sync_playwright
from core import dispatcher, query, scraper, excel_io

DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
LOG = DATA / "all_test.log"
RESULT = DATA / "all_test_result.json"
SITE = "https://bpbc.china-cba.net/"


def log(msg):
    line = f"[{datetime.now():%H:%M:%S}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


# dispatcher 的日志也写入同一文件
import logging
_root = logging.getLogger()
_root.setLevel(logging.INFO)
_h = logging.FileHandler(LOG, encoding="utf-8", mode="a")
_h.setFormatter(logging.Formatter("[%(asctime)s][%(name)s] %(message)s", datefmt="%H:%M:%S"))
_root.addHandler(_h)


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
    result = {"ok": False, "detail": {}}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False,
                args=["--disable-blink-features=AutomationControlled", "--window-size=1600,900"])
            ctx = browser.new_context(viewport={"width": 1600, "height": 900})
            page = ctx.new_page()
            page.set_default_timeout(15000)
            page.goto(SITE + "#/login", wait_until="domcontentloaded")
            time.sleep(3)
            log("== 请在弹出的浏览器中登录 ==")
            deadline = time.time() + 8 * 60
            while time.time() < deadline:
                dismiss(page)
                if "#/login" not in page.url:
                    break
                time.sleep(2)
            else:
                result["detail"]["login"] = "超时"
                browser.close()
                _save(result)
                return
            log(f"登录成功 {page.url}，开始连续测试")
            ctx.storage_state(path=str(SESSION_FILE))
            time.sleep(3)
            dismiss(page)
            time.sleep(2)

            # 1) 发函
            rows = excel_io.read_rows(DATA / "测试清单.xlsx")
            r = dispatcher.dispatch_single(page, rows[0], interval=2)
            log(f"[1]发函结果: {r}")
            result["detail"]["dispatch"] = r

            # 2) 回函查询
            try:
                q = query.query_to_excel(page)
                log(f"[2]回函查询 -> {q}")
                result["detail"]["query"] = q
            except Exception as e:
                result["detail"]["query"] = f"{type(e).__name__}: {e}"
                log(f"[2]查询异常: {e}")

            # 3) 信息抓取
            try:
                b = scraper.scrape_bank_info(page)
                n = scraper.scrape_notice(page)
                log(f"[3]抓取 -> {b} / {n}")
                result["detail"]["scrape"] = [b, n]
            except Exception as e:
                result["detail"]["scrape"] = f"{type(e).__name__}: {e}"
                log(f"[3]抓取异常: {e}")

            browser.close()
            result["ok"] = result["detail"].get("dispatch", {}).get("状态") == "成功"
    except Exception as e:
        result["detail"]["fatal"] = f"{type(e).__name__}: {e}"
        log(f"致命异常: {result['detail']['fatal']}")
    _save(result)


def _save(result):
    with open(RESULT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    log(f"结果 -> {RESULT}")


if __name__ == "__main__":
    main()
