# -*- coding: utf-8 -*-
"""勘察批量制函: 点击新增后第二条卡片的 DOM 结构(id/值/容器数)"""
import json
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "recon" / "batch_make_add_card.json"
LOG = DATA / "recon" / "batch_make_add_card.log"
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


def dump_state(page, tag):
    """dump 所有卡片容器 + confirmArray id + 输入值"""
    st = {"tag": tag, "cards": []}
    try:
        st["box_border_count"] = page.locator(".box-border").count()
    except Exception as e:
        st["box_border_count"] = f"err:{e}"
    try:
        ids = page.eval_on_selector_all(
            "[id^='confirmArray']",
            "els => els.map(e => e.id + '=' + (e.value !== undefined ? e.value : e.innerText))")
        st["confirm_ids"] = ids
    except Exception as e:
        st["confirm_ids"] = f"err:{e}"
    # 每张卡片的内部备注输入框数量
    try:
        notes = page.evaluate("""() => {
            const cards = [...document.querySelectorAll('.box-border')];
            return cards.map((c, i) => {
                const inp = c.querySelector('input[placeholder*="内部备注"],textarea[placeholder*="内部备注"]');
                return `card${i}:${inp ? '有' : '无'}`;
            });
        }""")
        st["card_notes"] = notes
    except Exception as e:
        st["card_notes"] = f"err:{e}"
    # 表单校验错误信息
    try:
        errs = page.eval_on_selector_all(".el-form-item__error, .el-message--error, .el-form-item.is-error",
            "els => els.map(e => (e.innerText||'').trim() + '|cls:' + e.className).filter(t=>t)")
        st["form_errors"] = errs[:20]
    except Exception as e:
        st["form_errors"] = f"err:{e}"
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

            # 进入批量制函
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
            result["before_add"] = dump_state(page, "before_add")
            log(f"新增前: box_border={result['before_add']['box_border_count']}")

            # 点新增
            if not js_click_text(page, "新增"):
                result["err"] = "未找到新增按钮"
                browser.close()
                _save(result)
                return
            time.sleep(5)
            result["after_add"] = dump_state(page, "after_add")
            log(f"新增后: box_border={result['after_add']['box_border_count']}")
            log(f"confirm_ids 数: {len(result['after_add'].get('confirm_ids', []))}")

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