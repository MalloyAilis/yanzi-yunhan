# -*- coding: utf-8 -*-
"""
确定版步进录制器:
- JS 监听 click/input/change
- 每2秒 dump: 全部弹窗全文 + 下拉面板HTML结构 + 全部表单字段值 + 按钮
- 用户逐参数操作(每个参数之间停顿几秒)
- 保存 data/recon/final_record.json
"""
import json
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
LOG = RECON / "final_record.log"
OUT = RECON / "final_record.json"
SITE = "https://bpbc.china-cba.net/"

JS_LISTENERS = """
window.__ev = [];
document.addEventListener('click', e => {
  const el = e.target;
  window.__ev.push({ts: Date.now(), type:'click', tag:el.tagName, text:(el.innerText||'').trim().slice(0,60),
    ph:(el.getAttribute&&el.getAttribute('placeholder'))||'', cls:(el.className||'').toString().slice(0,70),
    outer:(el.outerHTML||'').slice(0,200)});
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
"""


def log(msg):
    line = f"[{datetime.now():%H:%M:%S}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def dump_state(page):
    st = {"ts": datetime.now().isoformat(), "url": page.url}
    # 所有可见弹窗/面板全文
    st["panels"] = []
    try:
        for sel in (".el-dialog", ".el-drawer", ".el-message-box", ".el-select-dropdown",
                    ".el-cascader-panel", ".el-picker-panel", ".el-popover"):
            for el in page.query_selector_all(sel):
                try:
                    txt = el.inner_text()[:600]
                    vis = el.is_visible()
                    if txt.strip():
                        st["panels"].append({"sel": sel, "visible": vis, "text": txt})
                except Exception:
                    pass
    except Exception:
        pass
    # 所有输入字段
    st["fields"] = []
    try:
        for el in page.query_selector_all("input,textarea"):
            try:
                t = el.get_attribute("type") or ""
                if t == "hidden":
                    continue
                v = ""
                try:
                    v = el.input_value()[:50]
                except Exception:
                    v = el.get_attribute("value") or ""
                st["fields"].append({
                    "ph": el.get_attribute("placeholder") or "",
                    "v": v, "ro": "ro" if el.get_attribute("readonly") is not None else "",
                    "cls": (el.class_name if hasattr(el, "class_name") else "") or ""})
            except Exception:
                pass
    except Exception:
        pass
    st["buttons"] = []
    try:
        st["buttons"] = [t.strip() for t in page.eval_on_selector_all(
            "button,.el-button", "els => els.map(e => e.innerText)") if t and t.strip()]
    except Exception:
        pass
    return st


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
            try:
                page.evaluate(JS_LISTENERS)
            except Exception as e:
                log(f"监听注入失败: {e}")
            log("== 请登录, 然后逐参数操作(每个参数操作后停顿3-5秒): ==")
            log("== 1.选项目名称 2.选被审计企业 3.选银行名称 4.填银行账号 ==")
            log("== 5.开户行名称 6.省 7.市 8.详细地址 9.询证日期(开始/结束) ==")
            log("== 10.点下一步->确定 11.点保存 12.点返回 ==")

            deadline = time.time() + 12 * 60
            while time.time() < deadline:
                try:
                    evs = page.evaluate("window.__ev && window.__ev.splice(0, window.__ev.length)")
                    if evs:
                        for e in evs:
                            transcript.append({"evt": e})
                            log(f"  EVT {e['type']} <{e['tag']}> text={e.get('text','')!r} ph={e.get('ph','')!r} val={e.get('val','')!r}")
                            if e.get("outer"):
                                log(f"       outerHTML={e['outer']!r}")
                except Exception:
                    pass
                st = dump_state(page)
                # 记录关键帧: 弹窗/面板有变化 或 字段值有变化
                transcript.append({"st": st})
                time.sleep(2)
            browser.close()
    except Exception as e:
        log(f"异常: {type(e).__name__}: {e}")

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(transcript, f, ensure_ascii=False, indent=2)
    log(f"记录 -> {OUT} 共 {len(transcript)} 条")


if __name__ == "__main__":
    main()
