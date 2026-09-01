# -*- coding: utf-8 -*-
"""勘察3: 列表为何空 + 批量下载按钮是否存在(含disabled/hidden) + 已回函筛选"""
import json
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "recon" / "batch_download_map3.json"
LOG = DATA / "recon" / "batch_download_map3.log"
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
        const target = btns.filter(b => b.innerText.trim() === text);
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

            # 进入列表页, 不点查询, 等 12 秒
            page.goto(SITE + "#/confirm/list", wait_until="domcontentloaded", timeout=60000)
            time.sleep(6)
            dismiss(page)
            time.sleep(8)

            # 完整页面可见文本(前 1500 字)
            try:
                body = page.inner_text("body")
                result["body_text"] = body[:1500]
                log("页面文本(前300): " + body[:300].replace("\n", " | "))
            except Exception as e:
                result["body_text"] = f"err:{e}"
                log(f"读文本失败: {e}")

            # 所有按钮(含 disabled/hidden, 全部)
            btns = page.evaluate("""() => {
                const out = [];
                for (const b of document.querySelectorAll('button,.el-button,[class*=btn],[class*=button]')) {
                    const t = (b.innerText||'').trim();
                    if (t) out.push({t, cls:(b.className||'').toString().slice(0,60),
                        vis:b.offsetParent!==null, dis:b.disabled||false});
                }
                return out;
            }""")
            result["all_buttons"] = btns
            log("全部按钮: " + json.dumps([b["t"] for b in btns], ensure_ascii=False))

            # 表格区域(空/有数据)
            result["table_rows"] = page.locator(".el-table__body tbody tr").count()
            log(f"表格行数: {result['table_rows']}")
            try:
                empty = page.locator(".el-table__empty-block, .el-table__empty-text").first
                if empty.count() > 0:
                    result["empty_text"] = empty.inner_text()
                    log(f"空表提示: {empty.inner_text()}")
            except Exception:
                pass

            # 尝试: 状态筛选 = 已回函
            try:
                st = page.locator(".el-form-item", has_text="状态").first
                stsel = st.locator(".el-select").first
                stsel.click()
                time.sleep(2)
                opts = page.eval_on_selector_all(".el-select-dropdown:visible .el-select-dropdown__item",
                    "els => els.map(e => e.innerText.trim()).filter(t=>t)")
                result["status_options"] = opts
                log(f"状态选项: {opts}")
                # 选已回函
                target = next((t for t in opts if "已回函" in t), None)
                if target:
                    page.locator(f".el-select-dropdown:visible .el-select-dropdown__item:text('{target}')").first.click()
                    time.sleep(1.5)
                    js_click(page, "查询")
                    time.sleep(5)
                    dismiss(page)
                    time.sleep(2)
                    result["after_replied_query_rows"] = page.locator(".el-table__body tbody tr").count()
                    log(f"已回函查询后行数: {result['after_replied_query_rows']}")
                    result["after_replied_buttons"] = page.evaluate("""() => {
                        const out=[];
                        for (const b of document.querySelectorAll('button,.el-button')) {
                            const t=(b.innerText||'').trim();
                            if (t && b.offsetParent!==null) out.push(t);
                        }
                        return out;
                    }""")
                    log(f"已回函查询后按钮: {result['after_replied_buttons']}")
                    try:
                        rows = page.eval_on_selector_all(".el-table__body tbody tr",
                            "els => els.slice(0,3).map(e => Array.from(e.children).map(td => td.innerText.trim()))")
                        result["replied_rows"] = rows
                        for r in rows:
                            log(f"行: {r}")
                    except Exception as e:
                        log(f"读行失败: {e}")
                else:
                    log("未找到已回函选项")
            except Exception as e:
                log(f"状态筛选失败: {e}")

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