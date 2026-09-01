# -*- coding: utf-8 -*-
"""勘察批量制函窗口: 点批量制函→点确定→记录一窗口多函证结构"""
import json
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "recon" / "batch_make_form.json"
LOG = DATA / "recon" / "batch_make_form.log"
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
    """JS 点击第一个可见文本==text 的元素"""
    return page.evaluate("""(text) => {
        const btns = [...document.querySelectorAll('button,span,a,[class*=btn],[class*=button],[class*=opera]')];
        const target = btns.filter(b => b.offsetParent !== null && b.innerText.trim() === text);
        if (target.length > 0) { target[0].click(); return true; }
        return false;
    }""", text)


def snap(page, name, result, body_len=3500):
    r = {"url": page.url, "buttons": [], "inputs": [], "table_headers": [], "dialogs": [], "body": ""}
    try:
        r["buttons"] = [t.strip() for t in page.eval_on_selector_all(
            "button,.el-button", "els => els.map(e => e.innerText)") if t and t.strip()]
    except Exception:
        pass
    try:
        r["inputs"] = []
        for el in page.query_selector_all("input,textarea"):
            try:
                ph = el.get_attribute("placeholder") or ""
                t = el.get_attribute("type") or ""
                lbl = el.evaluate("e => { const l=e.closest('.el-form-item'); return l ? (l.querySelector('.el-form-item__label')||{}).innerText||'' : ''; }")
                r["inputs"].append({"ph": ph, "type": t, "label": (lbl or "").strip()})
            except Exception:
                pass
    except Exception:
        pass
    try:
        r["table_headers"] = [t.strip() for t in page.eval_on_selector_all(
            ".el-table__header th", "els => els.map(e => e.innerText)") if t and t.strip()]
    except Exception:
        pass
    try:
        r["dialogs"] = [t.strip() for t in page.eval_on_selector_all(
            ".el-dialog,.el-message-box", "els => els.map(e => e.innerText)") if t and t.strip()]
    except Exception:
        pass
    try:
        r["body"] = page.inner_text("body")[:body_len]
    except Exception:
        pass
    result[name] = r
    log(f"  [{name}] url={r['url'][:80]} 按钮={r['buttons'][:15]}")


def main():
    result = {"generated_at": datetime.now().isoformat(), "pages": {}}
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

            # 1. 列表页 → 点批量制函
            page.goto(SITE + "#/confirm/list", wait_until="domcontentloaded", timeout=60000)
            time.sleep(6)
            dismiss(page)
            time.sleep(2)
            if not js_click(page, "批量制函"):
                log("未找到批量制函按钮")
            time.sleep(3)
            dismiss(page)
            time.sleep(1)
            # 记录弹窗
            try:
                dlg = page.locator(".el-dialog,.el-message-box").first
                if dlg.count() > 0 and dlg.is_visible(timeout=2000):
                    result["dialog_text"] = dlg.inner_text()
                    log(f"弹窗: {dlg.inner_text()[:400]}")
            except Exception:
                pass
            # 2. 点确定
            if not js_click(page, "确定"):
                if not js_click(page, "确 定"):
                    log("未找到确定按钮")
                    snap(page, "batch_dialog", result["pages"])
            time.sleep(6)
            dismiss(page)
            time.sleep(1)

            # 3. 记录批量制函窗口
            snap(page, "batch_form", result["pages"], body_len=4000)
            try:
                page.screenshot(path=str(DATA / "recon" / "batch_make_form.png"))
            except Exception:
                pass

            # 4. 点新增行
            for text in ["新增", "添加", "增加", "新增一行", "添加一行", "新增函证"]:
                if js_click(page, text):
                    time.sleep(3)
                    log(f"点击新增: {text}")
                    snap(page, "batch_form_after_add", result["pages"], body_len=4000)
                    try:
                        page.screenshot(path=str(DATA / "recon" / "batch_make_form_add.png"))
                    except Exception:
                        pass
                    break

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