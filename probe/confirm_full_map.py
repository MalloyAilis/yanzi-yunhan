# -*- coding: utf-8 -*-
"""全面勘察函证管理界面: 列表/制函/批量/回函/详情, 记录功能元素与联系"""
import json
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
OUT = DATA / "recon" / "confirm_full_map.json"
LOG = DATA / "recon" / "confirm_full_map.log"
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


def snap(page, name, result):
    """记录页面功能元素"""
    r = {"url": page.url, "buttons": [], "inputs": [], "table_headers": [], "row_ops": [], "dialogs": [], "body": ""}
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
        r["row_ops"] = [t.strip() for t in page.eval_on_selector_all(
            ".el-table__body .el-button,.el-table__fixed-right .el-button,.el-table__body span.operaBtn,.el-table__fixed-right span.operaBtn",
            "els => els.map(e => e.innerText)") if t and t.strip()]
    except Exception:
        pass
    try:
        r["dialogs"] = [t.strip() for t in page.eval_on_selector_all(
            ".el-dialog,.el-message-box", "els => els.map(e => e.innerText)") if t and t.strip()]
    except Exception:
        pass
    try:
        r["body"] = page.inner_text("body")[:2500]
    except Exception:
        pass
    result[name] = r
    log(f"  [{name}] url={r['url']} 按钮={r['buttons'][:12]} 表头={r['table_headers'][:16]}")


def main():
    result = {"generated_at": datetime.now().isoformat(), "pages": {}}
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
            # 处理错误页
            for _ in range(3):
                if "chrome-error" in page.url or "chromewebdata" in page.url:
                    log("错误页, 重导航...")
                    try:
                        page.goto(SITE + "#/index", wait_until="domcontentloaded", timeout=60000)
                    except Exception:
                        pass
                    time.sleep(5)
                    dismiss(page)
                else:
                    break

            # 1. 函证列表页
            page.goto(SITE + "#/confirm/list", wait_until="domcontentloaded", timeout=60000)
            time.sleep(4)
            dismiss(page)
            snap(page, "confirm_list", result["pages"])
            # 状态筛选下拉选项
            try:
                page.locator(".el-select").nth(4).click(); time.sleep(1.5)
                opts = [t.strip() for t in page.eval_on_selector_all(
                    ".el-select-dropdown__item", "els => els.map(e => e.innerText)") if t and t.strip()]
                result["pages"]["confirm_list"]["status_options"] = opts
                log(f"  状态选项: {opts}")
                page.keyboard.press("Escape"); time.sleep(1)
            except Exception as e:
                log(f"状态选项失败: {e}")

            # 2. 查看第一行函证详情
            try:
                view = page.locator(".el-table__body span:text('查看'),.el-table__body .el-button:text('查看'),.el-table__fixed-right span:text('查看'),.el-table__fixed-right .el-button:text('查看')").first
                if view.count() > 0:
                    view.click(force=True, timeout=4000); time.sleep(4)
                    dismiss(page)
                    snap(page, "confirm_detail", result["pages"])
                    page.go_back(); time.sleep(3)
                    dismiss(page)
            except Exception as e:
                log(f"查看详情失败: {e}")

            # 3. 批量函证制作
            try:
                page.goto(SITE + "#/confirm/list", wait_until="domcontentloaded", timeout=60000)
                time.sleep(3)
                dismiss(page)
                btn = page.locator("button:text('批量函证制作'),span:text('批量函证制作')").first
                if btn.count() > 0:
                    btn.click(); time.sleep(3)
                    dismiss(page)
                    snap(page, "batch_make", result["pages"])
                    # 记录弹窗/上传
                    try:
                        fi = page.locator("input[type=file]").first
                        if fi.count() > 0:
                            result["pages"]["batch_make"]["file_input"] = fi.get_attribute("accept") or "any"
                    except Exception:
                        pass
                    page.keyboard.press("Escape"); time.sleep(1)
                    page.goto(SITE + "#/confirm/list", wait_until="domcontentloaded", timeout=60000)
                    time.sleep(3)
                    dismiss(page)
            except Exception as e:
                log(f"批量制函失败: {e}")

            # 4. 回函情况
            try:
                # 尝试从导航/列表找回函入口
                found = False
                for sel in ["text=回函情况", "text=回函查询", "text=回函"]:
                    try:
                        el = page.locator(sel).first
                        if el.count() > 0 and el.is_visible(timeout=1500):
                            el.click(); time.sleep(4)
                            dismiss(page)
                            snap(page, "reply_status", result["pages"])
                            found = True
                            break
                    except Exception:
                        continue
                if not found:
                    # 尝试直接路由
                    for route in ["#/confirm/reply", "#/confirm/replyList", "#/confirm/back", "#/confirm/backList"]:
                        try:
                            page.goto(SITE + route, wait_until="domcontentloaded", timeout=30000)
                            time.sleep(3)
                            dismiss(page)
                            if "confirm" in page.url:
                                snap(page, "reply_status", result["pages"])
                                found = True
                                break
                        except Exception:
                            continue
                if not found:
                    log("未找到回函情况入口")
            except Exception as e:
                log(f"回函情况失败: {e}")

            # 5. 单个函证制作页字段
            try:
                page.goto(SITE + "#/confirm/make?flag=new&parentP=defaultMenu", wait_until="domcontentloaded", timeout=60000)
                time.sleep(4)
                dismiss(page)
                snap(page, "confirm_make", result["pages"])
            except Exception as e:
                log(f"制函页失败: {e}")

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