# -*- coding: utf-8 -*-
"""
只读侦察 v2:
- 自动处理登录后的协议弹窗(已阅读并同意 -> 下一步 -> 关闭)
- dump 导航区 HTML 看清结构
- 按已知菜单文字逐个点击, 抓每个页面的路由/按钮/表头/标签页/正文
- 只读, 不点 新建/提交/删除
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
PAGES = RECON / "pages"
PAGES.mkdir(exist_ok=True)
SESSION_FILE = DATA / "session.json"
LOG_FILE = RECON / "recon.log"
SITE = "https://bpbc.china-cba.net/"
NAV_ITEMS = ["首页", "被审计企业管理", "项目管理", "函证管理", "信息专区"]


def log(msg: str):
    line = f"[{datetime.now():%H:%M:%S}] {msg}"
    print(line, flush=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def dismiss_dialogs(page):
    """处理协议/规则弹窗"""
    for _ in range(5):
        try:
            if page.locator("text=已阅读并同意").first.is_visible(timeout=2000):
                page.locator("text=已阅读并同意").first.click()
                log("  点了[已阅读并同意]")
                time.sleep(2)
                continue
            if page.locator("button:text('下一步')").first.is_visible(timeout=1500):
                page.locator("button:text('下一步')").first.click()
                log("  点了[下一步]")
                time.sleep(2)
                continue
            if page.locator("button:text('关闭')").first.is_visible(timeout=1500):
                page.locator("button:text('关闭')").first.click()
                log("  点了[关闭]")
                time.sleep(2)
                continue
        except Exception:
            pass
        break


def dump_page(page, name: str) -> dict:
    info = {"name": name, "url": "", "title": "", "buttons": [], "links": [],
            "table_headers": [], "tabs": [], "inputs": [], "body": ""}
    try:
        info["url"] = page.url
        info["title"] = page.title()
        try:
            info["buttons"] = list(dict.fromkeys([_clean(t) for t in page.eval_on_selector_all(
                "button,a[class*='btn'],.btn,.el-button", "els => els.map(e => e.innerText)")
                if _clean(t) and len(_clean(t)) <= 20]))
        except Exception:
            pass
        try:
            links = page.eval_on_selector_all("a[href]", "els => els.map(e => ({t:e.innerText,h:e.getAttribute('href')}))")
            seen = set()
            for l in links:
                t, h = _clean(l.get("t", "")), l.get("h", "")
                if h and h not in seen and "javascript" not in h.lower():
                    seen.add(h)
                    info["links"].append({"text": t, "href": h})
        except Exception:
            pass
        try:
            info["table_headers"] = [_clean(t) for t in page.eval_on_selector_all(
                "th", "els => els.map(e => e.innerText)") if _clean(t)]
        except Exception:
            pass
        try:
            info["tabs"] = [_clean(t) for t in page.eval_on_selector_all(
                ".el-tabs__item,.ant-tabs-tab,[role='tab'],.tab-item", "els => els.map(e => e.innerText)") if _clean(t)]
        except Exception:
            pass
        try:
            info["inputs"] = [_clean(t) for t in page.eval_on_selector_all(
                "input", "els => els.map(e => e.getAttribute('placeholder') || '')") if _clean(t)]
        except Exception:
            pass
        try:
            info["body"] = page.inner_text("body")[:4000]
        except Exception:
            pass
        try:
            page.screenshot(path=str(PAGES / f"{name}.png"))
        except Exception:
            pass
    except Exception as e:
        info["error"] = f"{type(e).__name__}: {e}"
    return info


def main():
    result = {"site": SITE, "generated_at": datetime.now().isoformat(), "pages": {}}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False,
                args=["--disable-blink-features=AutomationControlled"])
            context = browser.new_context(storage_state=str(SESSION_FILE),
                viewport={"width": 1600, "height": 900})
            page = context.new_page()
            page.set_default_timeout(20000)
            log(f"加载会话, 打开 {SITE}")
            page.goto(SITE, wait_until="domcontentloaded")
            time.sleep(8)
            dismiss_dialogs(page)
            time.sleep(3)

            # dump 导航区 HTML
            try:
                nav_html = page.eval_on_selector_all(
                    "header,nav,.header,.nav,.top,.layout-header",
                    "els => els.map(e => e.outerHTML.slice(0,3000))")
                result["nav_html"] = nav_html
                log(f"导航区HTML片段数: {len(nav_html)}")
            except Exception as e:
                log(f"nav html 抓取异常: {e}")

            home = dump_page(page, "01_home")
            result["pages"]["home"] = home
            log(f"首页: URL={home['url']} 按钮={home['buttons']}")
            log(f"首页body前300: {home['body'][:300]}")

            idx = 2
            for menu in NAV_ITEMS:
                try:
                    log(f"点击菜单: {menu}")
                    clicked = False
                    try:
                        loc = page.locator(f"text={menu}").first
                        if loc.count() > 0:
                            loc.click()
                            clicked = True
                    except Exception:
                        pass
                    if not clicked:
                        log(f"  未找到 {menu}, 跳过")
                        continue
                    time.sleep(4)
                    dismiss_dialogs(page)
                    time.sleep(2)
                    slug = f"{idx:02d}_{menu}"
                    info = dump_page(page, slug)
                    result["pages"][slug] = info
                    log(f"  URL={info['url']} | 按钮={info['buttons']} | 表头={info['table_headers']} | 标签={info['tabs']}")
                    idx += 1
                    page.goto(SITE, wait_until="domcontentloaded")
                    time.sleep(4)
                    dismiss_dialogs(page)
                    time.sleep(2)
                except Exception as e:
                    log(f"  菜单 {menu} 异常: {type(e).__name__}: {e}")
                    try:
                        page.goto(SITE, wait_until="domcontentloaded")
                        time.sleep(4)
                    except Exception:
                        pass
            browser.close()
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"
        log(f"异常: {result['error']}")

    out = RECON / "recon_map.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    log(f"结果写入 -> {out}")


if __name__ == "__main__":
    main()
