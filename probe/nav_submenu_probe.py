# -*- coding: utf-8 -*-
"""勘察导航「函证管理」子菜单 + 批量制函界面"""
import json
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "recon" / "nav_submenu.json"
LOG = DATA / "recon" / "nav_submenu.log"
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

            # 1. 分析导航菜单结构 (悬停展开子菜单)
            time.sleep(2)
            nav_info = {"nav_items": [], "submenus": {}}
            try:
                # 找导航里的菜单项(常见 .el-menu-item, .el-submenu__title, .nav, a)
                items = []
                for sel in [".el-menu-item", ".el-submenu__title", ".nav-item", "header a", ".el-menu a"]:
                    try:
                        for el in page.query_selector_all(sel):
                            try:
                                t = el.inner_text().strip()
                                if t and t not in items:
                                    items.append(t)
                            except Exception:
                                pass
                    except Exception:
                        pass
                nav_info["nav_items"] = items
                log(f"导航项: {items}")
            except Exception as e:
                log(f"导航分析失败: {e}")

            # 2. 悬停/点击 函证管理, 展开子菜单
            submenu_texts = []
            try:
                # 悬停
                for sel in [".el-submenu__title:text('函证管理')", "text=函证管理"]:
                    try:
                        el = page.locator(sel).first
                        if el.count() > 0:
                            el.hover(timeout=3000)
                            time.sleep(2)
                            break
                    except Exception:
                        continue
                # 收集所有可见菜单文字
                submenu_texts = [t.strip() for t in page.eval_on_selector_all(
                    ".el-menu *,.el-menu-item,.el-submenu__title,.el-submenu .el-menu li",
                    "els => els.map(e => e.innerText)") if t and t.strip()]
                nav_info["submenu_visible"] = submenu_texts
                log(f"展开后菜单: {submenu_texts[:40]}")
            except Exception as e:
                log(f"展开菜单失败: {e}")
            result["nav"] = nav_info

            # 3. 点击 批量制函 (从展开菜单)
            clicked = None
            for text in ["批量制函", "批量函证制作", "批量制作", "批量新增", "批量制作函证"]:
                try:
                    el = page.locator(f".el-menu li:text('{text}'),li:text('{text}'),span:text('{text}'),a:text('{text}')").first
                    if el.count() > 0:
                        el.click(force=True, timeout=4000)
                        log(f"点击菜单: {text}")
                        clicked = text
                        time.sleep(5)
                        dismiss(page)
                        break
                except Exception as e:
                    log(f"点击{text}: {e}")
            if clicked:
                r = {"url": page.url, "buttons": [], "inputs": [], "table_headers": [], "body": ""}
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
                    r["body"] = page.inner_text("body")[:3000]
                except Exception:
                    pass
                result["page_after_click"] = r
                log(f"点击后: url={r['url']} 按钮={r['buttons'][:15]} 表头={r['table_headers'][:16]}")
                # 尝试点新增行
                for text in ["新增", "添加", "增加", "新增一行", "添加一行"]:
                    try:
                        el = page.locator(f"button:text('{text}'),span:text('{text}'),.operaBtn:text('{text}')").first
                        if el.count() > 0:
                            el.click(force=True, timeout=3000)
                            time.sleep(3)
                            r2 = {"url": page.url, "buttons": [], "inputs": [], "table_headers": [], "body": ""}
                            try:
                                r2["buttons"] = [t.strip() for t in page.eval_on_selector_all(
                                    "button,.el-button", "els => els.map(e => e.innerText)") if t and t.strip()]
                                r2["inputs"] = []
                                for el2 in page.query_selector_all("input,textarea"):
                                    try:
                                        ph = el2.get_attribute("placeholder") or ""
                                        t = el2.get_attribute("type") or ""
                                        lbl = el2.evaluate("e => { const l=e.closest('.el-form-item'); return l ? (l.querySelector('.el-form-item__label')||{}).innerText||'' : ''; }")
                                        r2["inputs"].append({"ph": ph, "type": t, "label": (lbl or "").strip()})
                                    except Exception:
                                        pass
                            except Exception:
                                pass
                            try:
                                r2["table_headers"] = [t.strip() for t in page.eval_on_selector_all(
                                    ".el-table__header th", "els => els.map(e => e.innerText)") if t and t.strip()]
                            except Exception:
                                pass
                            try:
                                r2["body"] = page.inner_text("body")[:3000]
                            except Exception:
                                pass
                            result["page_after_add"] = r2
                            log(f"新增后: 按钮={r2['buttons'][:15]} 表头={r2['table_headers'][:16]}")
                            break
                    except Exception:
                        continue
                try:
                    page.screenshot(path=str(DATA / "recon" / "batch_make_page.png"))
                except Exception:
                    pass
            else:
                log("未找到批量制函菜单")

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