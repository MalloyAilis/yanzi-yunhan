# -*- coding: utf-8 -*-
"""勘察「批量制函」功能界面: 找入口, 记录窗口结构(一窗口多函证)"""
import json
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "recon" / "batch_make_full.json"
LOG = DATA / "recon" / "batch_make_full.log"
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


def snap(page, name, result, body_len=2000):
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
    log(f"  [{name}] 按钮={r['buttons'][:15]} 表头={r['table_headers'][:16]}")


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

            # 1. 函证列表页 - 找批量制函入口
            page.goto(SITE + "#/confirm/list", wait_until="domcontentloaded", timeout=60000)
            time.sleep(4)
            dismiss(page)
            snap(page, "confirm_list", result["pages"], body_len=1200)
            # 记录所有可见文本按钮(含 el-button, span.operaBtn, a)
            try:
                all_btns = [t.strip() for t in page.eval_on_selector_all(
                    "button,.el-button,a,span.operaBtn", "els => els.map(e => e.innerText)") if t and t.strip()]
                result["pages"]["confirm_list"]["all_buttons"] = all_btns
                log(f"  全部按钮: {all_btns}")
            except Exception:
                pass

            # 2. 尝试点击 批量制函/批量函证制作/批量制作
            clicked = False
            for text in ["批量制函", "批量函证制作", "批量制作", "批量新增"]:
                try:
                    el = page.locator(f"button:text('{text}'),span:text('{text}'),a:text('{text}'),.operaBtn:text('{text}')").first
                    if el.count() > 0:
                        el.click(force=True, timeout=4000)
                        log(f"点击: {text}")
                        time.sleep(4)
                        dismiss(page)
                        clicked = True
                        break
                except Exception as e:
                    log(f"点击{text}失败: {e}")
            if not clicked:
                log("未找到批量制函按钮, 检查路由")
                for route in ["#/confirm/batchMake", "#/confirm/batchMakeNew", "#/confirm/makeBatch", "#/confirm/batchMakePage", "#/confirm/batch"]:
                    try:
                        page.goto(SITE + route, wait_until="domcontentloaded", timeout=30000)
                        time.sleep(3)
                        dismiss(page)
                        if "confirm" in page.url:
                            log(f"路由 {route} 有效")
                            snap(page, "batch_make_page", result["pages"], body_len=2500)
                            break
                    except Exception:
                        continue

            # 3. 记录当前页面(可能是批量制函窗口)
            if clicked:
                snap(page, "batch_make", result["pages"], body_len=2500)
                # 尝试找新增行按钮
                for text in ["新增", "添加", "增加一行", "添加函证", "新增一行"]:
                    try:
                        el = page.locator(f"button:text('{text}'),span:text('{text}'),.operaBtn:text('{text}')").first
                        if el.count() > 0:
                            el.click(force=True, timeout=3000)
                            time.sleep(3)
                            log(f"点击新增: {text}")
                            snap(page, "batch_make_after_add", result["pages"], body_len=3000)
                            break
                    except Exception:
                        continue
                # 截图
                try:
                    page.screenshot(path=str(DATA / "recon" / "batch_make_full.png"))
                except Exception:
                    pass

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