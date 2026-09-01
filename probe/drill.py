# -*- coding: utf-8 -*-
"""
只读钻探 v4: 看清关键流程(只点开查看, 绝不保存/提交/上传)
关键修复: 协议弹窗在每次跳转后重弹, 必须每跳转后都 dismiss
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
LOG_FILE = RECON / "drill.log"
SITE = "https://bpbc.china-cba.net/"


def log(msg: str):
    line = f"[{datetime.now():%H:%M:%S}] {msg}"
    print(line, flush=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def dismiss(page):
    """关闭协议/规则弹窗, 循环直到没有弹窗按钮"""
    for _ in range(8):
        try:
            if page.locator("text=已阅读并同意").first.is_visible(timeout=1200):
                page.locator("text=已阅读并同意").first.click(); log("  [dismiss] 已阅读并同意"); time.sleep(1.5); continue
            if page.locator("button:text('下一步')").first.is_visible(timeout=1200):
                page.locator("button:text('下一步')").first.click(); log("  [dismiss] 下一步"); time.sleep(1.5); continue
            if page.locator("button:text('关闭')").first.is_visible(timeout=1200):
                page.locator("button:text('关闭')").first.click(); log("  [dismiss] 关闭"); time.sleep(1.5); continue
        except Exception:
            pass
        break


def goto(page, url, wait=5):
    page.goto(url, wait_until="domcontentloaded")
    time.sleep(wait)
    dismiss(page)
    time.sleep(2)


def snap(page, name):
    info = {"name": name, "url": "", "buttons": [], "inputs": [], "dialogs": [], "body": ""}
    try:
        info["url"] = page.url
        try:
            info["buttons"] = [_clean(t) for t in page.eval_on_selector_all(
                "button,.el-button,.btn", "els => els.map(e => e.innerText)") if _clean(t) and len(_clean(t)) <= 12]
        except Exception:
            pass
        try:
            info["inputs"] = [_clean(t) for t in page.eval_on_selector_all(
                "input,textarea", "els => els.map(e => e.getAttribute('placeholder') || e.getAttribute('name') || '')") if _clean(t)]
        except Exception:
            pass
        try:
            info["dialogs"] = [_clean(t) for t in page.eval_on_selector_all(
                ".el-dialog,.el-drawer,.el-message-box", "els => els.map(e => e.innerText.slice(0,1500))") if _clean(t)]
        except Exception:
            pass
        try:
            info["body"] = page.inner_text("body")[:3000]
        except Exception:
            pass
        page.screenshot(path=str(PAGES / f"{name}.png"))
    except Exception as e:
        info["error"] = f"{type(e).__name__}: {e}"
    return info


def click_and_snap(page, text, name):
    try:
        loc = page.locator(f"text={text}").first
        if loc.count() == 0:
            log(f"  [skip] 找不到 {text}")
            return None
        loc.click(); time.sleep(3)
        dismiss(page); time.sleep(1)
        info = snap(page, name)
        log(f"  [{name}] URL={info['url']} 按钮={info['buttons'][:15]}")
        # 关闭
        for ct in ("取消", "关闭", "返回", "返 回"):
            try:
                c = page.locator(f"button:text('{ct}')").first
                if c.count() > 0 and c.is_visible(timeout=1200):
                    c.click(); time.sleep(1); break
            except Exception:
                pass
        return info
    except Exception as e:
        log(f"  [{name}] 异常: {type(e).__name__}: {e}")
        return None


def main():
    result = {}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False,
                args=["--disable-blink-features=AutomationControlled"])
            context = browser.new_context(storage_state=str(SESSION_FILE),
                viewport={"width": 1600, "height": 900})
            page = context.new_page()
            page.set_default_timeout(12000)
            goto(page, SITE, wait=8)

            # ===== 函证管理页 =====
            log("进入函证管理")
            goto(page, "https://bpbc.china-cba.net/#/confirm/list", wait=6)
            base = snap(page, "A_confirm_list")
            log(f"函证管理: 按钮={base['buttons']}")

            # 1) 状态筛选下拉选项
            try:
                sel = page.locator(".el-select").first
                if sel.count() > 0 and sel.is_visible(timeout=3000):
                    sel.click(); time.sleep(2)
                    opts = [_clean(t) for t in page.eval_on_selector_all(
                        ".el-select-dropdown__item", "els => els.map(e => e.innerText)") if _clean(t)]
                    result["status_options"] = opts
                    log(f"状态筛选选项: {opts}")
                    page.keyboard.press("Escape"); time.sleep(1)
                else:
                    log("  未找到 .el-select")
            except Exception as e:
                log(f"状态下拉读取异常: {e}")

            # 2) 切到"待回函"看有数据行
            try:
                sel = page.locator(".el-select").first
                sel.click(); time.sleep(1)
                it = page.locator(".el-select-dropdown__item:text('待回函')").first
                if it.count() > 0 and it.is_visible(timeout=3000):
                    it.click(); time.sleep(2)
                    page.locator("button:text('查询')").first.click(); time.sleep(4)
                    dismiss(page); time.sleep(1)
                    info = snap(page, "B_list_daHuihan")
                    result["list_daHuihan"] = {"buttons": info["buttons"], "body": info["body"][:2000]}
                    log(f"  [待回函] body前200: {info['body'][:200]}")
            except Exception as e:
                log(f"  切待回函异常: {e}")

            # 3) 函证制作 表单
            log("点[函证制作]查看表单")
            r = click_and_snap(page, "函证制作", "C_hanzheng_zhizuo")
            if r:
                result["hanzheng_zhizuo"] = {"buttons": r["buttons"], "inputs": r["inputs"][:40], "body": r["body"][:2500]}
                goto(page, "https://bpbc.china-cba.net/#/confirm/list", wait=4)

            # 4) 批量制函 弹窗
            log("点[批量制函]查看弹窗")
            r = click_and_snap(page, "批量制函", "D_piliang_zhihan")
            if r:
                result["piliang_zhihan"] = {"buttons": r["buttons"], "inputs": r["inputs"][:40], "dialogs": r["dialogs"], "body": r["body"][:2000]}
                goto(page, "https://bpbc.china-cba.net/#/confirm/list", wait=4)

            # 5) 批量下载 弹窗
            log("点[批量下载]查看弹窗")
            r = click_and_snap(page, "批量下载", "E_piliang_xiazai")
            if r:
                result["piliang_xiazai"] = {"buttons": r["buttons"], "inputs": r["inputs"][:40], "dialogs": r["dialogs"], "body": r["body"][:2000]}
                goto(page, "https://bpbc.china-cba.net/#/confirm/list", wait=4)

            # ===== 项目管理 -> 制函 =====
            log("进入项目管理, 点[制函]")
            goto(page, "https://bpbc.china-cba.net/#/projectManagement/list", wait=5)
            r = click_and_snap(page, "制函", "F_xiangmu_zhihan")
            if r:
                result["xiangmu_zhihan"] = {"buttons": r["buttons"], "inputs": r["inputs"][:40], "body": r["body"][:2500]}

            # ===== 信息专区 =====
            log("进入银行信息")
            goto(page, "https://bpbc.china-cba.net/#/informationZone/bankInfo", wait=5)
            r = snap(page, "G_bank_info")
            result["bank_info"] = {"buttons": r["buttons"], "body": r["body"][:2500]}
            log(f"银行信息: 按钮={r['buttons']}")

            log("进入通知公告")
            goto(page, "https://bpbc.china-cba.net/#/informationZone/notice", wait=5)
            r = snap(page, "H_notice")
            result["notice"] = {"buttons": r["buttons"], "body": r["body"][:2500]}
            log(f"通知公告: 按钮={r['buttons']}")

            browser.close()
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"
        log(f"总异常: {result['error']}")

    out = RECON / "drill_map.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    log(f"结果写入 -> {out}")


if __name__ == "__main__":
    main()
