# -*- coding: utf-8 -*-
"""探查省/市级联选择器结构: 选银行后点省/市输入框, dump 面板HTML"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

from playwright.sync_api import sync_playwright

DATA = BASE / "data"
LOG = DATA / "recon" / "cascader_probe.log"
OUT = DATA / "recon" / "cascader_probe.json"
SESSION_FILE = DATA / "session.json"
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


def click_text(page, text):
    try:
        locs = page.locator(f"text='{text}'")
        for i in range(locs.count()):
            loc = locs.nth(i)
            if loc.is_visible(timeout=1000):
                loc.click()
                return True
    except Exception:
        pass
    return False


def select_dropdown(page, placeholder, value):
    """选项目/被审计企业/银行"""
    from core import dispatcher
    dispatcher._select(page, placeholder, value)


def select_company(page, name):
    from core import dispatcher
    dispatcher._select_company(page, name)


def dump_panels(page, tag):
    """dump 级联面板结构"""
    info = {"tag": tag, "panels": []}
    for sel in (".el-cascader-panel", ".el-cascader-menu", ".el-popper", ".el-select-dropdown"):
        for el in page.query_selector_all(sel):
            try:
                if el.is_visible():
                    info["panels"].append({"sel": sel, "html": el.inner_html()[:2000], "text": el.inner_text()[:500]})
            except Exception:
                pass
    # 所有可见的 li/span 文本(级联节点)
    try:
        info["nodes"] = page.eval_on_selector_all(
            ".el-cascader-node, .el-cascader-menu li, .el-select-dropdown__item",
            "els => els.filter(e=>e.offsetParent!==null).map(e=>e.innerText.trim())")
    except Exception:
        info["nodes"] = []
    return info


def main():
    result = {}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False, args=["--disable-blink-features=AutomationControlled", "--window-size=1600,900"])
            ctx = browser.new_context(storage_state=str(SESSION_FILE), viewport={"width": 1600, "height": 900})
            page = ctx.new_page()
            page.set_default_timeout(15000)
            page.goto(SITE + "#/confirm/list", wait_until="domcontentloaded")
            time.sleep(8)
            dismiss(page)
            # 进制函
            click_text(page, "函证制作")
            time.sleep(3)
            dismiss(page)
            from core import dispatcher
            # 选项目/企业/银行(触发省/市自动带出)
            dispatcher._select(page, "请选择项目名称", "示例项目2025年年审")
            dispatcher._select_company(page, "示例企业有限公司")
            dispatcher._select(page, "请选择银行名称", "中国邮政储蓄银行股份有限公司")
            time.sleep(2)
            # 记录省/市当前值
            result["省当前"] = page.locator("input[placeholder*='省']").first.input_value()
            result["市当前"] = page.locator("input[placeholder*='市']").first.input_value()
            log(f"选银行后 省={result['省当前']} 市={result['市当前']}")
            # 点省输入框
            page.locator("input[placeholder*='省']").first.click()
            time.sleep(2)
            result["省面板"] = dump_panels(page, "省")
            log(f"省面板节点: {result['省面板'].get('nodes', [])[:20]}")
            page.keyboard.press("Escape")
            time.sleep(1)
            # 点市输入框
            page.locator("input[placeholder*='市']").first.click()
            time.sleep(2)
            result["市面板"] = dump_panels(page, "市")
            log(f"市面板节点: {result['市面板'].get('nodes', [])[:20]}")
            page.keyboard.press("Escape")
            page.screenshot(path=str(DATA / "recon" / "cascader.png"))
            browser.close()
    except Exception as e:
        result["err"] = f"{type(e).__name__}: {e}"
        log(f"异常: {result['err']}")
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    log(f"结果 -> {OUT}")


if __name__ == "__main__":
    main()
