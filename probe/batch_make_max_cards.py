# -*- coding: utf-8 -*-
"""勘察批量制函单窗口卡片数上限: 连续点新增 30 次, 记录卡片数变化/报错/按钮状态"""
import json
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "recon" / "batch_make_max_cards.json"
LOG = DATA / "recon" / "batch_make_max_cards.log"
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


def js_click_text(page, text):
    return page.evaluate("""(text) => {
        const btns = [...document.querySelectorAll('button,span,a,[class*=btn],[class*=button],[class*=opera]')];
        const target = btns.filter(b => b.offsetParent !== null && b.innerText.trim() === text);
        if (target.length > 0) { target[0].click(); return true; }
        return false;
    }""", text)


def card_state(page):
    """返回当前卡片数 + 是否出现错误提示"""
    st = {}
    try:
        st["cards"] = page.locator(".box-border").count()
    except Exception as e:
        st["cards"] = f"err:{e}"
    try:
        st["errors"] = page.eval_on_selector_all(
            ".el-message--error,.el-message--warning,.el-message__content",
            "els => els.map(e => (e.innerText||'').trim()).filter(t=>t)")[:5]
    except Exception:
        st["errors"] = []
    return st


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
            if not js_click_text(page, "批量制函"):
                result["err"] = "未找到批量制函入口"
                browser.close()
                _save(result)
                return
            time.sleep(3)
            dismiss(page)
            time.sleep(1)
            js_click_text(page, "确定")
            time.sleep(6)
            dismiss(page)
            time.sleep(1)

            # 初始 1 张
            result["steps"] = [{"n": 0, **card_state(page)}]
            log(f"初始卡片数: {result['steps'][0]['cards']}")

            MAX_ADD = 30
            for i in range(1, MAX_ADD + 1):
                before = result["steps"][-1]["cards"]
                if isinstance(before, int) and before >= 30:
                    log(f"已达 30 张, 停止")
                    break
                if not js_click_text(page, "新增"):
                    result["steps"].append({"n": i, "add_click": False, **card_state(page)})
                    log(f"第{i}次点新增失败(按钮消失?)")
                    break
                time.sleep(3.5)
                st = {"n": i, "add_click": True, **card_state(page)}
                result["steps"].append(st)
                cards = st["cards"]
                errs = st.get("errors", [])
                if isinstance(cards, int) and cards > before:
                    log(f"新增{i}张后卡片数={cards} (+{cards-before})")
                else:
                    log(f"新增{i}次后卡片数未增({cards}), 错误={errs[:2]}")
                    if i > 3:  # 连续 1 次未增就停(可能达上限)
                        break

            result["final_cards"] = result["steps"][-1]["cards"]
            result["final_errors"] = result["steps"][-1].get("errors", [])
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