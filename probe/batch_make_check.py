# -*- coding: utf-8 -*-
"""检查批量制函结果状态: 登录→confirm/list→查最近函证状态 + 勘察保存/提交按钮行为"""
import json
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "batch_make_check.json"
LOG = DATA / "batch_make_check.log"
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

            # 1. 函证列表: 查最近状态
            page.goto(SITE + "#/confirm/list", wait_until="domcontentloaded", timeout=60000)
            time.sleep(6)
            dismiss(page)
            time.sleep(2)
            try:
                trs = page.eval_on_selector_all(
                    ".el-table__body tbody tr,.el-table__fixed-body-wrapper tbody tr",
                    "els => els.map(e => Array.from(e.children).map(td => td.innerText.trim()))")
                result["list_rows"] = trs
                for tr in trs[:5]:
                    log(f"列表行: {tr}")
            except Exception as e:
                log(f"列表读取失败: {e}")

            # 2. 查看批量制函按钮行为: 进入窗口, 检查"保存"按钮是否=保存草稿
            page.reload(wait_until="domcontentloaded", timeout=60000)
            time.sleep(4)
            dismiss(page)
            if js_click(page, "批量制函"):
                time.sleep(3)
                dismiss(page)
                time.sleep(1)
                js_click(page, "确定")
                time.sleep(6)
                dismiss(page)
                # dump 所有按钮 (含 tooltip/隐藏)
                try:
                    btns = page.evaluate("""() => {
                        const out = [];
                        for (const b of document.querySelectorAll('button,.el-button,[class*=btn]')) {
                            const t = b.innerText.trim();
                            if (t) out.push({t, cls: b.className, dis: b.disabled});
                        }
                        return out;
                    }""")
                    result["save_btns"] = btns
                    for b in btns:
                        if "保存" in b["t"] or "提交" in b["t"]:
                            log(f"按钮: {b}")
                except Exception as e:
                    log(f"按钮勘察失败: {e}")
                # 悬停"保存"看提示
                try:
                    el = page.locator("button:text('保存')").first
                    if el.count() > 0:
                        el.hover(timeout=2000)
                        time.sleep(1.5)
                        tip = page.evaluate("""() => {
                            const tips = [...document.querySelectorAll('[role=tooltip],.el-tooltip__popper')];
                            return tips.map(t => t.innerText.trim()).filter(t => t && t.includes('保存'));
                        }""")
                        result["save_tooltip"] = tip
                        log(f"保存按钮提示: {tip}")
                except Exception as e:
                    log(f"悬停失败: {e}")
                # 页面文本找"保存即提交"相关说明
                try:
                    body = page.inner_text("body")
                    idx = body.find("保存")
                    result["save_context"] = body[max(0, idx-100):idx+200]
                except Exception:
                    pass
            else:
                log("未找到批量制函入口")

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