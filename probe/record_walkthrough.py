# -*- coding: utf-8 -*-
"""
M2 录制走查脚本:
- 打开浏览器(全新会话) -> 用户手动登录
- 登录成功后, 用户手动走一遍制函(项目管理->制函->基础信息->下一步->询证内容->保存, 不提交)
- 每2秒记录一帧: URL/按钮/输入框(input/textarea/select及其标签与选项)/表格/正文/截图
- 检测到「再制作一笔」或超时15分钟自动结束, 保存 data/recon/walkthrough.json
"""
import json
import re
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
RECON = DATA / "recon"
RECON.mkdir(exist_ok=True)
SNAPS = RECON / "walk_snaps"
SNAPS.mkdir(exist_ok=True)
OUT = RECON / "walkthrough.json"
LOG = RECON / "walkthrough.log"
SITE = "https://bpbc.china-cba.net/"
SESSION_FILE = DATA / "session.json"


def log(msg):
    line = f"[{datetime.now():%H:%M:%S}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def _clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def rich_snapshot(page):
    """抓取当前页面的丰富 DOM 结构"""
    snap = {"ts": datetime.now().isoformat(), "url": page.url, "inputs": [], "buttons": [],
            "radios": [], "checkboxes": [], "selects": [], "tables": [], "body": "", "title": ""}
    try:
        snap["title"] = page.title()
        # 输入框: 标签+占位+名称+值
        for el in page.query_selector_all("input,textarea"):
            try:
                t = el.get_attribute("type") or ""
                ph = el.get_attribute("placeholder") or ""
                nm = el.get_attribute("name") or ""
                val = el.input_value() if t != "file" else (el.get_attribute("value") or "")
                label = ""
                # 尝试找关联label或前置文本
                try:
                    lbl = el.evaluate("e => { const l=e.closest('.el-form-item'); return l ? (l.querySelector('.el-form-item__label')||{}).innerText||'' : ''; }")
                    label = _clean(lbl or "")
                except Exception:
                    pass
                snap["inputs"].append({"type": t, "placeholder": ph, "name": nm, "value": val[:50], "label": label})
            except Exception:
                pass
        # 单选
        for el in page.query_selector_all("input[type=radio]"):
            try:
                v = el.evaluate("e => e.value")
                checked = el.is_checked()
                lbl = el.evaluate("e => (e.closest('label')||{}).innerText || ''")
                snap["radios"].append({"value": _clean(str(v))[:30], "checked": checked, "label": _clean(lbl or "")[:60]})
            except Exception:
                pass
        # 复选框
        for el in page.query_selector_all("input[type=checkbox]"):
            try:
                lbl = el.evaluate("e => (e.closest('label')||{}).innerText || ''")
                snap["checkboxes"].append({"checked": el.is_checked(), "label": _clean(lbl or "")[:60]})
            except Exception:
                pass
        # 下拉
        for el in page.query_selector_all("select"):
            try:
                opts = el.evaluate("e => Array.from(e.options).map(o => o.text)")
                snap["selects"].append({"options": opts})
            except Exception:
                pass
        # 按钮
        try:
            snap["buttons"] = [_clean(t) for t in page.eval_on_selector_all(
                "button,.el-button", "els => els.map(e => e.innerText)") if _clean(t) and len(_clean(t)) <= 15]
        except Exception:
            pass
        # 表格
        try:
            trs = page.eval_on_selector_all(
                "table tr", "els => els.map(e => Array.from(e.children).map(td => td.innerText.trim().slice(0,80)))")
            snap["tables"] = [tr for tr in trs if tr and any(tr)][:40]
        except Exception:
            pass
        snap["body"] = page.inner_text("body")[:3000]
    except Exception as e:
        snap["error"] = f"{type(e).__name__}: {e}"
    return snap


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


def main():
    frames = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False,
                args=["--disable-blink-features=AutomationControlled", "--window-size=1600,900"])
            ctx = browser.new_context(viewport={"width": 1600, "height": 900})
            page = ctx.new_page()
            page.set_default_timeout(15000)
            log(f"打开 {SITE + '#/login'}")
            page.goto(SITE, wait_until="domcontentloaded")
            time.sleep(3)
            log("== 请在弹出的浏览器中登录 ==")
            login_deadline = time.time() + 10 * 60
            logged = False
            while time.time() < login_deadline:
                dismiss(page)
                if ("#/login" not in page.url):
                    logged = True
                    break
                time.sleep(2)
            if not logged:
                log("超时未登录")
                browser.close()
                return
            log(f"登录成功: {page.url}  会话保存中...")
            ctx.storage_state(path=str(SESSION_FILE))
            log(f"新会话已保存 -> {SESSION_FILE}")

            log("== 请现在手动走一遍制函: 项目管理->制函->填基础信息->下一步->填询证内容->点保存(不提交) ==")
            log("== 脚本每2秒记录一帧, 出现「再制作一笔」或15分钟自动结束 ==")
            snap_idx = 0
            deadline = time.time() + 15 * 60
            stopped = False
            while time.time() < deadline and not stopped:
                try:
                    f = rich_snapshot(page)
                    frames.append(f)
                    snap_idx += 1
                    try:
                        page.screenshot(path=str(SNAPS / f"{snap_idx:03d}_{f['url'].split('#')[-1][:20].replace('/','_')}.png"))
                    except Exception:
                        pass
                    # 检测「再制作一笔」
                    try:
                        if page.locator("text=再制作一笔").first.is_visible(timeout=500):
                            log("检测到「再制作一笔」(已保存成功), 自动结束录制")
                            stopped = True
                    except Exception:
                        pass
                except Exception as e:
                    log(f"帧采集异常: {e}")
                time.sleep(2)
            browser.close()
    except Exception as e:
        log(f"异常: {type(e).__name__}: {e}")

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"frames": frames, "count": len(frames),
                   "ended": datetime.now().isoformat()}, f, ensure_ascii=False, indent=2)
    log(f"录制完成, {len(frames)} 帧 -> {OUT}")


if __name__ == "__main__":
    main()
