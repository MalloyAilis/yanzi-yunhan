# -*- coding: utf-8 -*-
"""
可行性探针 v2 (M1):
- 打开真实浏览器 -> 进入 bpbc 登录页
- 每5秒记录当前URL/标题到日志(诊断)
- 每15秒截图一张(诊断)
- 检测登录成功(URL离开 #/login) -> 保存会话 + 终截图
- 重启浏览器加载会话 -> 验证免登录直达
输出: data/probe_result.json
"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
DATA.mkdir(exist_ok=True)
SESSION_FILE = DATA / "session.json"
SCREENSHOT = DATA / "post_login.png"
SNAP_DIR = DATA / "snaps"
SNAP_DIR.mkdir(exist_ok=True)
RESULT_FILE = DATA / "probe_result.json"
LOG_FILE = DATA / "probe.log"
LOGIN_URL = "https://bpbc.china-cba.net/#/login"
SITE = "https://bpbc.china-cba.net/"


def log(msg: str):
    line = f"[{datetime.now():%H:%M:%S}] {msg}"
    print(line, flush=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def is_logged_in(url: str) -> bool:
    return ("#/login" not in url) and url.startswith("https://bpbc.china-cba.net")


def main():
    result = {"ok": False, "stage": "start", "detail": ""}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=False,
                args=["--disable-blink-features=AutomationControlled", "--window-size=1600,900"],
            )
            context = browser.new_context(viewport={"width": 1600, "height": 900})
            page = context.new_page()
            page.set_default_timeout(30000)

            log(f"打开 {LOGIN_URL}")
            page.goto(LOGIN_URL, wait_until="domcontentloaded")
            log("== 浏览器窗口已打开, 请在【这个窗口】中手动登录 ==")
            log("== 登录成功后无需任何操作, 探针自动检测 ==")

            deadline = time.time() + 15 * 60
            snap_idx = 0
            last_log = 0.0
            logged_in = False
            while time.time() < deadline:
                now = time.time()
                try:
                    url = page.url
                    title = page.title()
                except Exception:
                    url, title = "?", "?"
                if is_logged_in(url):
                    logged_in = True
                    log(f"检测到登录成功: URL={url}")
                    break
                if now - last_log > 5:
                    last_log = now
                    log(f"等待中... URL={url} | 标题={title[:40]}")
                if now % 15 < 3 and page.url != "":
                    snap_idx += 1
                    try:
                        page.screenshot(path=str(SNAP_DIR / f"snap_{snap_idx:02d}.png"))
                    except Exception:
                        pass
                time.sleep(2)
            else:
                result["stage"] = "wait_login"
                result["detail"] = "15分钟内未检测到登录成功"
                log("超时: 未检测到登录(最后一帧截图保留在 snaps/)")
                try:
                    page.screenshot(path=str(DATA / "timeout_snapshot.png"))
                except Exception:
                    pass
                _write_result(result)
                return

            if not logged_in:
                _write_result(result)
                return

            time.sleep(5)
            logged_url = page.url
            context.storage_state(path=str(SESSION_FILE))
            log(f"会话已保存 -> {SESSION_FILE} (大小 {SESSION_FILE.stat().st_size} 字节)")
            page.screenshot(path=str(SCREENSHOT))
            log(f"登录后截图 -> {SCREENSHOT}")
            body_text = ""
            try:
                body_text = page.inner_text("body")[:3000]
            except Exception:
                pass
            page_title = page.title()
            browser.close()

            # ---- 阶段3: 重启浏览器, 加载会话, 验证免登录 ----
            log("重启浏览器加载会话, 验证免登录...")
            with sync_playwright() as p2:
                browser2 = p2.chromium.launch(headless=False)
                context2 = browser2.new_context(
                    storage_state=str(SESSION_FILE),
                    viewport={"width": 1600, "height": 900},
                )
                page2 = context2.new_page()
                page2.set_default_timeout(30000)
                page2.goto(SITE, wait_until="domcontentloaded")
                time.sleep(6)
                reload_url = page2.url
                reload_logged = is_logged_in(reload_url)
                log(f"重启后URL: {reload_url} | 免登录直达: {'是' if reload_logged else '否'}")
                if reload_logged:
                    page2.screenshot(path=str(DATA / "reload_logged_in.png"))
                browser2.close()

            result = {
                "ok": reload_logged,
                "stage": "done",
                "detail": {
                    "post_login_url": logged_url,
                    "page_title": page_title,
                    "body_text_sample": body_text,
                    "reload_url": reload_url,
                    "session_saved": SESSION_FILE.exists(),
                    "session_size": SESSION_FILE.stat().st_size if SESSION_FILE.exists() else 0,
                },
            }
            log("探针完成")
    except Exception as e:
        result["stage"] = "error"
        result["detail"] = f"{type(e).__name__}: {e}"
        log(f"异常: {result['detail']}")

    _write_result(result)


def _write_result(result: dict):
    with open(RESULT_FILE, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    log(f"结果写入 -> {RESULT_FILE}")


if __name__ == "__main__":
    main()
