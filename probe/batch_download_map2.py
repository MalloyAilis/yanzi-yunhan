# -*- coding: utf-8 -*-
"""勘察2: 查询出数据后 按钮区(批量下载)/行复选框/翻页/表格内容"""
import json
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "recon" / "batch_download_map2.json"
LOG = DATA / "recon" / "batch_download_map2.log"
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


def js_click(page, text):
    return page.evaluate("""(text) => {
        const btns = [...document.querySelectorAll('button,span,a,[class*=btn],[class*=button],[class*=opera]')];
        const target = btns.filter(b => b.offsetParent !== null && b.innerText.trim() === text);
        if (target.length > 0) { target[0].click(); return true; }
        return false;
    }""", text)


def main():
    result = {"generated_at": datetime.now().isoformat()}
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

            page.goto(SITE + "#/confirm/list", wait_until="domcontentloaded", timeout=60000)
            time.sleep(6)
            dismiss(page)
            time.sleep(2)

            # 点查询(无筛选)拉出数据
            if js_click(page, "查询"):
                time.sleep(5)
                dismiss(page)
                time.sleep(2)

            result["after_query_rows"] = page.locator(".el-table__body tbody tr").count()
            log(f"查询后行数: {result['after_query_rows']}")

            # 按钮区(含批量下载)
            btns = page.evaluate("""() => {
                const out = [];
                for (const b of document.querySelectorAll('button,.el-button,[class*=btn]')) {
                    const t = (b.innerText||'').trim();
                    if (t && b.offsetParent!==null) out.push({t, cls:(b.className||'').toString().slice(0,50)});
                }
                return out;
            }""")
            result["buttons"] = btns
            log("按钮: " + " | ".join(b["t"] for b in btns))

            # 行复选框
            result["row_checkboxes"] = page.locator(".el-table__body .el-checkbox").count()
            result["header_checkboxes"] = page.locator(".el-table__header-wrapper .el-checkbox").count()
            log(f"行复选框: {result['row_checkboxes']}, 表头复选框: {result['header_checkboxes']}")

            # 翻页
            result["pagination"] = page.evaluate("""() => {
                const p = document.querySelector('.el-pagination');
                if (!p) return {found:false};
                return {found:true, html:p.outerHTML.slice(0,600)};
            }""")
            log("翻页: " + json.dumps(result["pagination"], ensure_ascii=False)[:250])

            # 表格首行内容(前3行)
            rows = page.eval_on_selector_all(".el-table__body tbody tr",
                "els => els.slice(0,3).map(e => Array.from(e.children).map(td => td.innerText.trim()))")
            result["rows_sample"] = rows
            for r in rows:
                log(f"行: {r}")

            browser.close()
    except Exception as e:
        result["err"] = f"{type(e).__name__}: {e}"
        log(f"异常: {result['err']}")
    _save(result)


def _save(r):
    Path(OUT).parent.mkdir(exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=2)
    log(f"完成 -> {OUT}")


if __name__ == "__main__":
    main()