# -*- coding: utf-8 -*-
"""勘察函证列表批量下载: 按钮/复选框/翻页/公司筛选/批量下载行为"""
import json
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "recon" / "batch_download_map.json"
LOG = DATA / "recon" / "batch_download_map.log"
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

            # 1. 全部按钮
            btns = page.evaluate("""() => {
                const out = [];
                for (const b of document.querySelectorAll('button,.el-button,[class*=btn]')) {
                    const t = (b.innerText||'').trim();
                    if (t) out.push({t, cls: (b.className||'').toString().slice(0,40), vis: b.offsetParent!==null});
                }
                return out;
            }""")
            result["buttons"] = btns
            log("按钮: " + " | ".join(b["t"] for b in btns))

            # 2. 筛选区结构
            result["filters"] = page.evaluate("""() => {
                const out = [];
                for (const f of document.querySelectorAll('.el-form-item')) {
                    const label = (f.querySelector('.el-form-item__label')?.innerText||'').trim();
                    const inp = f.querySelector('input');
                    const ph = inp ? (inp.placeholder||'') : '';
                    const cls = f.querySelector('.el-select') ? 'el-select' : (inp ? 'input' : 'other');
                    out.push({label, ph, cls});
                }
                return out;
            }""")
            log("筛选项: " + json.dumps(result["filters"], ensure_ascii=False)[:400])

            # 3. 表格复选框结构
            cbs = page.evaluate("""() => {
                const boxes = [...document.querySelectorAll('.el-table__header-wrapper .el-checkbox,.el-table th .el-checkbox')];
                return boxes.map(b => ({cls: b.className, html: b.outerHTML.slice(0,150)}));
            }""")
            result["header_checkboxes"] = cbs
            result["row_checkboxes"] = page.locator(".el-table__body .el-checkbox").count()
            log(f"表头复选框数: {len(cbs)}, 行复选框数: {result['row_checkboxes']}")

            # 4. 翻页结构
            pag = page.evaluate("""() => {
                const p = document.querySelector('.el-pagination');
                if (!p) return {found: false};
                return {found: true, html: p.outerHTML.slice(0,500)};
            }""")
            result["pagination"] = pag
            log("翻页: " + json.dumps(pag, ensure_ascii=False)[:200])

            # 5. 表格当前行数
            trs = page.locator(".el-table__body tbody tr").count()
            result["current_rows"] = trs
            log(f"当前表格行数: {trs}")

            # 6. 尝试公司名称筛选: 点开下拉看选项
            try:
                sel = page.locator(".el-form-item", has_text="公司名称").first.locator(".el-select, input, .el-input").first
                sel.click()
                time.sleep(2)
                opts = page.eval_on_selector_all(".el-select-dropdown:visible .el-select-dropdown__item",
                    "els => els.map(e => e.innerText.trim()).filter(t=>t)")[:20]
                result["company_options_sample"] = opts
                log(f"公司名称下拉选项(前20): {opts}")
                page.keyboard.press("Escape")
                time.sleep(1)
            except Exception as e:
                log(f"公司筛选勘察失败: {e}")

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