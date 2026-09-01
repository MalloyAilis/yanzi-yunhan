# -*- coding: utf-8 -*-
"""
高精度事件录制器 v2:
- 注入 JS 监听器, 记录每一次 click/input/change: 元素tag/文本/值
- 每2秒 dump 所有表单字段当前值 + 可见弹窗 + 按钮
- 用户手动: 登录 -> 制函 -> 填基础信息(注意每个下拉怎么选) -> 下一步 -> 询证内容 -> 保存
- 保存 data/recon/event_record.json
"""
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

from playwright.sync_api import sync_playwright

DATA = BASE / "data"
RECON = DATA / "recon"
RECON.mkdir(exist_ok=True)
SESSION_FILE = DATA / "session.json"
LOG = RECON / "event_record.log"
OUT = RECON / "event_record.json"
SITE = "https://bpbc.china-cba.net/"

JS_LISTENERS = """
window.__ev = [];
document.addEventListener('click', e => {
  const el = e.target;
  const t = el.closest ? (el.closest('button,.el-button,a,label,.el-select,.el-cascader,input,.el-form-item') || el) : el;
  window.__ev.push({ts: Date.now(), type:'click', tag:t.tagName, text:(t.innerText||'').trim().slice(0,60),
    ph:(t.getAttribute&&t.getAttribute('placeholder'))||'', cls:(t.className||'').toString().slice(0,60)});
}, true);
document.addEventListener('input', e => {
  const el = e.target;
  window.__ev.push({ts: Date.now(), type:'input', tag:el.tagName,
    ph:(el.getAttribute&&el.getAttribute('placeholder'))||'', val:(el.value||'').slice(0,80)});
}, true);
document.addEventListener('change', e => {
  const el = e.target;
  window.__ev.push({ts: Date.now(), type:'change', tag:el.tagName,
    ph:(el.getAttribute&&el.getAttribute('placeholder'))||'', val:(el.value||'').slice(0,80)});
}, true);
window.__dirty = {};
"""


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


def dump_form_state(page):
    """dump 表单字段当前值 + 弹窗 + 按钮"""
    state = {"ts": datetime.now().isoformat(), "url": page.url, "fields": [], "dialogs": [], "buttons": []}
    try:
        for el in page.query_selector_all("input,textarea"):
            try:
                t = el.get_attribute("type") or ""
                if t == "hidden":
                    continue
                v = ""
                try:
                    v = el.input_value()[:60]
                except Exception:
                    v = el.get_attribute("value") or ""
                ph = el.get_attribute("placeholder") or ""
                readonly = "ro" if el.get_attribute("readonly") is not None else ""
                state["fields"].append({"ph": ph, "v": v, "ro": readonly, "t": t})
            except Exception:
                pass
    except Exception:
        pass
    try:
        state["buttons"] = [t.strip() for t in page.eval_on_selector_all(
            "button,.el-button", "els => els.map(e => e.innerText)") if t and t.strip()]
    except Exception:
        pass
    try:
        for sel in (".el-dialog", ".el-drawer", ".el-message-box"):
            for el in page.query_selector_all(sel):
                try:
                    txt = el.inner_text()[:500]
                    if txt.strip():
                        state["dialogs"].append(txt)
                except Exception:
                    pass
    except Exception:
        pass
    return state


def main():
    transcript = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False,
                args=["--disable-blink-features=AutomationControlled", "--window-size=1600,900"])
            ctx = browser.new_context(viewport={"width": 1600, "height": 900})
            page = ctx.new_page()
            page.set_default_timeout(15000)
            page.goto(SITE + "#/login", wait_until="domcontentloaded")
            time.sleep(3)
            # 注入监听器
            try:
                page.evaluate(JS_LISTENERS)
            except Exception as e:
                log(f"监听器注入失败: {e}")
            log("== 请登录, 然后手动完成一次完整制函(到保存) ==")
            log("== 注意: 请慢慢操作, 每个下拉选择/日期选择都做一遍, 我全程记录 ==")

            deadline = time.time() + 12 * 60
            while time.time() < deadline:
                dismiss(page)
                try:
                    evs = page.evaluate("window.__ev && window.__ev.splice(0, window.__ev.length)")
                    if evs:
                        for e in evs:
                            transcript.append({"event": e})
                            log(f"  EVT {e['type']} <{e['tag']}> text={e.get('text','')!r} ph={e.get('ph','')!r} val={e.get('val','')!r}")
                except Exception:
                    pass
                if "#/login" not in page.url:
                    # 已登录: 记录表单状态
                    st = dump_form_state(page)
                    # 只记录有变化的状态(简化: 每帧都记, 但字段只记非空)
                    transcript.append({"state": st})
                    if st["fields"] and any(f["v"] for f in st["fields"]):
                        log(f"  STATE url={st['url'].split('#')[-1][:30]} fields={[(f['ph'] or '?', f['v']) for f in st['fields'] if f['v']][:15]}")
                time.sleep(2)
            ctx.storage_state(path=str(SESSION_FILE))
            browser.close()
    except Exception as e:
        log(f"异常: {type(e).__name__}: {e}")

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(transcript, f, ensure_ascii=False, indent=2)
    log(f"事件记录 -> {OUT} 共 {len(transcript)} 条")


if __name__ == "__main__":
    main()
