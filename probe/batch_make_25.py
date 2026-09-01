# -*- coding: utf-8 -*-
"""分批批量制函验证: 25 行(>20上限) 应自动分 2 批执行"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "batch_make_25_result.json"
LOG = DATA / "batch_make_25.log"
SITE = "https://bpbc.china-cba.net/"

sys.path.insert(0, str(BASE))
from core import dispatcher, excel_io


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
    result = {"generated_at": datetime.now().isoformat()}
    f = DATA / "multitest" / "批量制函模板_25行.xlsx"
    rows = excel_io.read_rows(f)
    common = excel_io.read_common_params(f)
    log(f"读取 {len(rows)} 行 + 公共参数 {len(common)} 项")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False,
                args=["--disable-blink-features=AutomationControlled", "--window-size=1600,900"])
            ctx = browser.new_context(storage_state=str(SESSION_FILE), viewport={"width": 1600, "height": 900})
            page = ctx.new_page()
            page.set_default_timeout(15000)
            page.goto(SITE + "#/login", wait_until="domcontentloaded", timeout=60000)
            time.sleep(3)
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
            for _ in range(3):
                if "chrome-error" in page.url or "chromewebdata" in page.url:
                    try:
                        page.goto(SITE + "#/index", wait_until="domcontentloaded", timeout=60000)
                    except Exception:
                        pass
                    time.sleep(5)
                    dismiss(page)
                else:
                    break

            def progress(i, t, r):
                log(f"  [{i}/{t}] {r}")

            t0 = time.time()
            res = dispatcher.batch_make(page, rows, common=common, interval=1, progress=progress)
            result["results"] = res
            result["elapsed"] = round(time.time() - t0)
            ok = sum(1 for r in res if r.get("状态") == "成功")
            fail = [r for r in res if r.get("状态") != "成功"]
            log(f"完成: {ok}/{len(res)} 成功, 失败 {len(fail)}, 耗时{result['elapsed']}s")
            for r in fail[:5]:
                log(f"  失败: {r}")
            browser.close()
    except Exception as e:
        result["err"] = f"{type(e).__name__}: {e}"
        log(f"异常: {result['err']}")
    _save(result)


def _save(r):
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=2)
    log(f"完成 -> {OUT}")


if __name__ == "__main__":
    main()