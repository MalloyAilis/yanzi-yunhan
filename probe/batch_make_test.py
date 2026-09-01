# -*- coding: utf-8 -*-
"""验证批量制函(一窗口多函证): 登录→批量制函→填公共区+多卡片→保存"""
import json
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "batch_make_test_result.json"
LOG = DATA / "batch_make_test.log"
SITE = "https://bpbc.china-cba.net/"

import sys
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
    result = {}
    # 读模板数据（批量制函模板）
    tmpl = BASE / "data" / "multitest" / "批量制函模板_3行.xlsx"
    rows = excel_io.read_rows(tmpl)
    common = excel_io.read_common_params(tmpl)
    result["rows"] = rows
    result["common"] = common
    result["row_count"] = len(rows)
    # 公共区默认值(验证用, 与事务所信息一致)
    if not common or not common.get("回函地址"):
        common = {
            "回函地址": "北京市西城区金融大街12号12层1001",
            "回函联系人": "某某某",
            "回函电话": "010-12345678",
            "回函电子邮箱": "audit@example.com",
            "回函传真": "010-12345678",
            "回函邮编": "100044",
            "会计师事务所经办人姓名": "张三",
            "会计师事务所经办人职务": "项目经理",
            "会计师事务所经办人电话": "13800000000",
        }
    result["common_effective"] = common
    log(f"读取 {len(rows)} 行, 公共参数 {len(common)} 项")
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

            def progress(i, total, r):
                log(f"  [{i}/{total}] {r}")

            res = dispatcher.batch_make(page, rows, common=common, interval=2, progress=progress)
            result["dispatch"] = res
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