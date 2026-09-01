# -*- coding: utf-8 -*-
"""多量制函验证: 登录一次, 依次跑 逐条制函(发函清单模板,5行) + 批量制函(批量制函模板,5行)"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "multitest_result.json"
LOG = DATA / "multitest.log"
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
    dispatch_file = DATA / "multitest" / "发函清单模板_多量测试.xlsx"
    batch_file = DATA / "multitest" / "批量制函模板_多量测试.xlsx"
    rows_d = excel_io.read_rows(dispatch_file)
    rows_b = excel_io.read_rows(batch_file)
    common_b = excel_io.read_common_params(batch_file)
    log(f"逐条制函 {len(rows_d)} 行; 批量制函 {len(rows_b)} 行 + 公共参数 {len(common_b)} 项")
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

            # ===== 路径1: 逐条制函(发函清单模板) 多量 =====
            log("===== 路径1: 逐条制函(发函清单模板) 5行 =====")

            def prog_d(i, t, r):
                log(f"  [逐条 {i}/{t}] {r}")

            t0 = time.time()
            res_d = dispatcher.dispatch_batch(page, rows_d, interval=1, progress=prog_d)
            result["dispatch"] = res_d
            result["dispatch_elapsed"] = round(time.time() - t0)
            ok_d = sum(1 for r in res_d if r.get("状态") == "成功")
            log(f"逐条制函完成: {ok_d}/{len(res_d)} 成功, 耗时{result['dispatch_elapsed']}s")

            # ===== 路径2: 批量制函(批量制函模板) 多量 =====
            log("===== 路径2: 批量制函(批量制函模板) 5行 =====")

            def prog_b(i, t, r):
                log(f"  [批量 {i}/{t}] {r}")

            t0 = time.time()
            res_b = dispatcher.batch_make(page, rows_b, common=common_b, interval=1, progress=prog_b)
            result["batch_make"] = res_b
            result["batch_make_elapsed"] = round(time.time() - t0)
            ok_b = sum(1 for r in res_b if r.get("状态") == "成功")
            log(f"批量制函完成: {ok_b}/{len(res_b)} 成功, 耗时{result['batch_make_elapsed']}s")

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