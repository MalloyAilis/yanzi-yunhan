# -*- coding: utf-8 -*-
"""勘察4: 列表加载/批量下载元素定位/复选框交互/状态筛选"""
import json
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "recon" / "batch_download_map4.json"
LOG = DATA / "recon" / "batch_download_map4.log"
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
            time.sleep(4)

            # 1. 定位所有含"批量下载"文本的元素
            els = page.evaluate("""() => {
                const out = [];
                const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_ELEMENT);
                let n; let guard = 0;
                while ((n = walker.nextNode()) && guard < 20000) {
                    guard++;
                    const t = (n.innerText || '').trim();
                    if (t === '批量下载') {
                        out.push({tag: n.tagName, cls: (n.className||'').toString().slice(0,80),
                                  id: n.id || '', html: n.outerHTML.slice(0, 300)});
                    }
                }
                return out;
            }""")
            result["batch_download_els"] = els
            log(f"批量下载元素: {len(els)} 个")
            for e in els:
                log(f"  {e['tag']} cls={e['cls']} id={e['id']}")

            # 2. 点查询加载数据(若 0 行)
            n = page.locator(".el-table__body tbody tr").count()
            log(f"进入时行数: {n}")
            if n == 0:
                js_click(page, "查询")
                time.sleep(5)
                dismiss(page)
                time.sleep(2)
                n = page.locator(".el-table__body tbody tr").count()
                log(f"点查询后行数: {n}")
            result["row_count"] = n

            # 3. 若仍 0, 试 状态=待提交(单个) 查询
            if n == 0:
                try:
                    st = page.locator(".el-form-item", has_text="状态").first
                    st.locator(".el-select").first.click()
                    time.sleep(2)
                    opts = page.eval_on_selector_all(".el-select-dropdown:visible .el-select-dropdown__item",
                        "els => els.map(e => e.innerText.trim()).filter(t=>t)")
                    tgt = next((t for t in opts if "待提交" in t), None)
                    if tgt:
                        page.locator(f".el-select-dropdown:visible .el-select-dropdown__item:text('{tgt}')").first.click()
                        time.sleep(1)
                        js_click(page, "查询")
                        time.sleep(5)
                        dismiss(page)
                        time.sleep(2)
                        n = page.locator(".el-table__body tbody tr").count()
                        log(f"状态=待提交 查询后行数: {n}, 选项={tgt}")
                except Exception as e:
                    log(f"状态筛选失败: {e}")
            result["row_count_after"] = n

            # 4. 有数据则勾选首行复选框, 看批量下载按钮状态
            if n > 0:
                try:
                    cb = page.locator(".el-table__body tbody tr").first.locator(".el-checkbox").first
                    cb.click()
                    time.sleep(1.5)
                    result["checked"] = True
                    log("已勾选首行复选框")
                    # 再看批量下载元素状态(disabled/class变化)
                    els2 = page.evaluate("""() => {
                        const out = [];
                        for (const b of document.querySelectorAll('button,.el-button,[class*=btn],[class*=opera],span,a')) {
                            const t = (b.innerText||'').trim();
                            if (t === '批量下载') out.push({tag:b.tagName, cls:(b.className||'').toString().slice(0,80),
                                dis:b.disabled||false, vis:b.offsetParent!==null});
                        }
                        return out;
                    }""")
                    result["batch_download_after_check"] = els2
                    log(f"勾选后批量下载元素: {json.dumps(els2, ensure_ascii=False)}")
                    # 截图
                    shot = DATA / "recon" / "batch_download_checked.png"
                    page.screenshot(path=str(shot), full_page=True)
                    result["screenshot"] = str(shot)
                    log("已截图: " + str(shot))
                except Exception as e:
                    log(f"勾选失败: {e}")

            # 5. 表格首行内容
            try:
                rows = page.eval_on_selector_all(".el-table__body tbody tr",
                    "els => els.slice(0,3).map(e => Array.from(e.children).map(td => td.innerText.trim()))")
                result["rows_sample"] = rows
                for r in rows:
                    log(f"行: {r}")
            except Exception as e:
                log(f"读行失败: {e}")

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