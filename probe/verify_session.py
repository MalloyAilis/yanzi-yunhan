# -*- coding: utf-8 -*-
"""单独进程: 加载已保存会话, 验证免登录直达"""
import json
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SESSION_FILE = DATA / "session.json"
RESULT_FILE = DATA / "verify_result.json"
LOG_FILE = DATA / "verify.log"
SITE = "https://bpbc.china-cba.net/"


def log(msg: str):
    line = f"[{datetime.now():%H:%M:%S}] {msg}"
    print(line, flush=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def main():
    result = {"ok": False, "detail": ""}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False)
            context = browser.new_context(
                storage_state=str(SESSION_FILE),
                viewport={"width": 1600, "height": 900},
            )
            page = context.new_page()
            page.set_default_timeout(30000)
            log(f"加载会话 {SESSION_FILE}, 打开 {SITE}")
            page.goto(SITE, wait_until="domcontentloaded")
            time.sleep(8)  # 等 SPA 路由与登录态检查完成
            url = page.url
            logged = ("#/login" not in url)
            log(f"URL={url} | 免登录直达: {'是' if logged else '否(被踢回登录页)'}")
            page.screenshot(path=str(DATA / "verify_result.png"))
            title = page.title()
            body_sample = ""
            if logged:
                try:
                    body_sample = page.inner_text("body")[:3000]
                except Exception:
                    pass
            browser.close()
            result = {
                "ok": logged,
                "detail": {
                    "url": url,
                    "title": title,
                    "logged_in_without_manual_login": logged,
                    "body_sample": body_sample,
                },
            }
    except Exception as e:
        result["detail"] = f"{type(e).__name__}: {e}"

    with open(RESULT_FILE, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    log(f"结果 -> {RESULT_FILE}")


if __name__ == "__main__":
    main()
