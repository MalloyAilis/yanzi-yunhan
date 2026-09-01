# -*- coding: utf-8 -*-
"""详细填充勘察: 填卡0→新增→填卡1→dump全部字段最终值+校验错误+保存结果"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "recon" / "batch_make_fill_trace.json"
LOG = DATA / "recon" / "batch_make_fill_trace.log"
SITE = "https://bpbc.china-cba.net/"

sys.path.insert(0, str(BASE))
from core import dispatcher, excel_io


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


def dump_field_values(page, tag):
    """dump 全部 confirmArray 字段最终值 + 校验错误 + 截图"""
    st = {"tag": tag}
    vals = page.evaluate("""() => {
        const out = {};
        for (const e of document.querySelectorAll('[id^="confirmArray"]')) {
            out[e.id] = e.value !== undefined ? e.value : (e.innerText || '');
        }
        return out;
    }""")
    st["values"] = vals
    try:
        errs = page.eval_on_selector_all(".el-form-item__error, .el-message--error",
            "els => els.map(e => (e.innerText||'').trim()).filter(t=>t)")
        st["form_errors"] = errs[:20]
    except Exception as e:
        st["form_errors"] = f"err:{e}"
    try:
        shot = DATA / "recon" / f"fill_{tag}.png"
        page.screenshot(path=str(shot), full_page=True)
        st["screenshot"] = str(shot)
    except Exception as e:
        st["screenshot"] = f"err:{e}"
    return st


def main():
    result = {"generated_at": datetime.now().isoformat()}
    rows = excel_io.read_rows(BASE / "templates" / "批量制函模板.xlsx")
    common = excel_io.read_common_params(BASE / "templates" / "批量制函模板.xlsx")
    result["rows"] = [{k: str(v) for k, v in r.items()} for r in rows]
    log(f"模板读取 {len(rows)} 行")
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

            # 公共区
            for label, field_id in dispatcher.BM_COMMON_IDS.items():
                v = (common or {}).get(label)
                if v and str(v).strip():
                    try:
                        loc = page.locator(f"#{field_id}").first
                        if loc.count() > 0 and loc.get_attribute("readonly") is None:
                            loc.fill(str(v))
                            time.sleep(0.3)
                    except Exception:
                        pass

            # 填卡0
            log("填充卡片0 ...")
            dispatcher._bm_fill_card(page, 0, rows[0])
            result["card0_filled"] = dump_field_values(page, "card0")
            log("卡片0填充完成")

            # 新增卡1
            if not js_click_text(page, "新增"):
                result["err"] = "未找到新增按钮"
                browser.close()
                _save(result)
                return
            time.sleep(5)
            log("新增卡片1 ...")

            # 填卡1
            dispatcher._bm_fill_card(page, 1, rows[1] if len(rows) > 1 else rows[0])
            result["card1_filled"] = dump_field_values(page, "card1")
            log("卡片1填充完成")

            # 保存
            log("点击保存 ...")
            if js_click_text(page, "保存"):
                time.sleep(2)
                for _ in range(3):
                    if js_click_text(page, "确定"):
                        time.sleep(1.5)
                    else:
                        break
                time.sleep(3)
                result["after_save"] = dump_field_values(page, "after_save")
                log("保存完成")
                try:
                    msgs = page.eval_on_selector_all(".el-message, .el-message__content",
                        "els => els.map(e => (e.innerText||'').trim()).filter(t=>t)")
                    result["save_messages"] = msgs[:10]
                    log(f"保存提示: {msgs[:5]}")
                except Exception as e:
                    log(f"读取提示失败: {e}")
            else:
                result["after_save"] = {"err": "未找到保存按钮"}
                log("未找到保存按钮")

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