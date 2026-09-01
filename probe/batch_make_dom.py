# -*- coding: utf-8 -*-
"""勘察批量制函窗口 DOM 结构: 卡片容器class/每卡片form-item/placeholder分布"""
import json
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "recon" / "batch_make_dom.json"
LOG = DATA / "recon" / "batch_make_dom.log"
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

            # 进批量制函窗口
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
            log(f"窗口 URL: {page.url}")

            # dump 卡片区 DOM 结构
            dom = page.evaluate("""() => {
                const out = {cards: []};
                // 找含"基础信息"标题的卡片容器
                const heads = [...document.querySelectorAll('*')].filter(e => {
                    if (e.children.length === 0) return false;
                    const t = e.innerText || '';
                    return /^\\s*\\d+\\s*基础信息/.test(t) && e.children.length < 8;
                });
                out.head_nodes = heads.length;
                out.sample = heads.length ? heads[0].outerHTML.slice(0, 3000) : 'NO_CARD_HEAD';
                // 找所有 form-item
                const fis = [...document.querySelectorAll('.el-form-item')];
                out.form_item_count = fis.length;
                out.form_items = fis.map(f => {
                    const lbl = f.querySelector('.el-form-item__label');
                    const inp = f.querySelector('input,textarea');
                    return {
                        label: lbl ? lbl.innerText.trim() : '',
                        ph: inp ? (inp.getAttribute('placeholder') || '') : '',
                        type: inp ? (inp.getAttribute('type') || '') : ''
                    };
                });
                return out;
            }""")
            result["dom"] = dom
            log(f"卡片标题节点: {dom['head_nodes']}, form-item 数: {dom['form_item_count']}")
            # 记录 form-item 序列
            for fi in dom["form_items"]:
                log(f"  form-item: label={fi['label']!r} ph={fi['ph']!r} type={fi['type']}")
            # dump 一个卡片的完整 HTML (找含"基础信息"的最小容器)
            card_html = page.evaluate("""() => {
                const heads = [...document.querySelectorAll('*')].filter(e => {
                    if (e.children.length === 0) return false;
                    const t = e.innerText || '';
                    return /^\\s*\\d+\\s*基础信息/.test(t) && e.children.length < 8;
                });
                if (!heads.length) return 'NO_CARD';
                // 向上找包含"新增/删除"按钮的卡片容器
                let node = heads[0];
                for (let i = 0; i < 6; i++) {
                    if (node.innerText.includes('询证信息')) break;
                    node = node.parentElement;
                    if (!node) break;
                }
                return node ? node.outerHTML.slice(0, 6000) : 'NO_PARENT';
            }""")
            result["card_html"] = card_html

            # 点新增后, 再看 form-item 结构变化
            try:
                js_click(page, "新增")
                time.sleep(3)
                dom2 = page.evaluate("""() => {
                    const fis = [...document.querySelectorAll('.el-form-item')];
                    return fis.map(f => {
                        const lbl = f.querySelector('.el-form-item__label');
                        const inp = f.querySelector('input,textarea');
                        return {
                            label: lbl ? lbl.innerText.trim() : '',
                            ph: inp ? (inp.getAttribute('placeholder') || '') : '',
                            type: inp ? (inp.getAttribute('type') || '') : ''
                        };
                    });
                }""")
                result["dom_after_add"] = dom2
                log(f"新增后 form-item 数: {len(dom2)}")
            except Exception as e:
                log(f"新增失败: {e}")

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