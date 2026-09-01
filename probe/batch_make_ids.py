# -*- coding: utf-8 -*-
"""勘察批量制函窗口所有 input 的 id+placeholder+label (含第二卡片)"""
import json
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "recon" / "batch_make_ids.json"
LOG = DATA / "recon" / "batch_make_ids.log"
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
            js_click(page, "批量制函")
            time.sleep(3)
            dismiss(page)
            time.sleep(1)
            js_click(page, "确定")
            time.sleep(6)
            dismiss(page)
            time.sleep(1)

            # dump 所有 input id
            info = page.evaluate("""() => {
                const inputs = [...document.querySelectorAll('input[id],textarea[id]')];
                return inputs.map(el => ({
                    id: el.id,
                    ph: el.getAttribute('placeholder') || '',
                    type: el.getAttribute('type') || '',
                    label: (el.closest('.el-form-item')?.querySelector('.el-form-item__label')?.innerText || '').trim()
                }));
            }""")
            result["inputs"] = info
            log(f"input 数: {len(info)}")
            for i in info:
                log(f"  id={i['id']!r} ph={i['ph']!r} label={i['label']!r}")
            # 点新增再 dump
            try:
                js_click(page, "新增")
                time.sleep(3)
                info2 = page.evaluate("""() => {
                    const inputs = [...document.querySelectorAll('input[id],textarea[id]')];
                    return inputs.map(el => ({
                        id: el.id,
                        ph: el.getAttribute('placeholder') || '',
                        label: (el.closest('.el-form-item')?.querySelector('.el-form-item__label')?.innerText || '').trim()
                    }));
                }""")
                result["inputs_after_add"] = info2
                log(f"新增后 input 数: {len(info2)}")
            except Exception as e:
                log(f"新增失败: {e}")
            # 询证信息多选结构
            try:
                checks = page.evaluate("""() => {
                    const boxes = [...document.querySelectorAll('.el-checkbox,label.el-checkbox')];
                    return boxes.map(b => b.innerText.trim()).filter(t => t);
                }""")
                result["checkboxes"] = checks
                log(f"询证信息勾选项: {checks}")
            except Exception as e:
                log(f"勾选失败: {e}")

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