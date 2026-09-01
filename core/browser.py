# -*- coding: utf-8 -*-
"""Playwright 封装：唯一接触浏览器的模块
设计文档: docs/ARCHITECTURE.md 板块三（浏览器封装）
职责: 打开浏览器/登录会话判定(JWT exp)/弹窗处理。其余 core 模块只拿 page，
     不直接 import playwright。登录态 = localStorage token(约5分钟过期,活动续期)。
"""
import base64
import json
import os
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from playwright.sync_api import sync_playwright, Page
from core import config

# token 剩余时间阈值（分钟）：低于此值视为即将过期，需重新登录
SESSION_MIN_VALID = 3


def _ensure_browser_path():
    """打包分发时浏览器外置在 exe 同级 browsers/ 目录，通过环境变量指向。
    若该目录存在则优先使用，否则回退到系统默认(本机开发环境的 ms-playwright)。"""
    if config.BROWSERS_DIR.exists():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(config.BROWSERS_DIR))


@contextmanager
def open_browser(headless: bool = False, storage_state: str | None = None,
                 use_saved_session: bool = True):
    """打开浏览器，yield (page, context)。
    - storage_state 非 None：用指定会话
    - storage_state 为 None 且 use_saved_session=True：用已保存的 session.json
    - storage_state 为 None 且 use_saved_session=False：干净会话（登录用，
      避免过期 token 触发平台自动跳转导致 is_logged_in 误判）"""
    if storage_state is not None:
        state = storage_state
    elif use_saved_session and config.SESSION_FILE.exists():
        state = str(config.SESSION_FILE)
    else:
        state = None
    _ensure_browser_path()
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=headless,
            args=["--disable-blink-features=AutomationControlled"],
        )
        ctx = browser.new_context(
            storage_state=state,
            viewport={"width": 1600, "height": 900},
        )
        page = ctx.new_page()
        page.set_default_timeout(15000)
        try:
            yield page, ctx
        finally:
            browser.close()


def goto(page: Page, url: str, wait: float = 5.0):
    page.goto(url, wait_until="domcontentloaded")
    time.sleep(wait)
    dismiss_dialog(page)


def dismiss_dialog(page: Page):
    """关闭协议/规则弹窗（已阅读并同意→下一步→关闭）"""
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


def is_logged_in(page: Page) -> bool:
    """登录成功判定（与已验证的探针一致）：URL 已离开登录页且仍在本站。
    注: 微信登录跳转期间 page.evaluate 会抛异常，因此不用 localStorage 判断。"""
    url = page.url
    return ("#/login" not in url) and url.startswith(config.SITE)


def session_status(session_file: str | None = None) -> dict:
    """检测已保存会话的 token 有效期。
    返回 {status: 'valid'|'expired'|'missing', remain_min: float|None}
    token 过期时间来自 localStorage 中 token 的 JWT exp 字段。
    session_file 指定会话文件时读它，否则用默认 config.SESSION_FILE。"""
    path = Path(session_file) if session_file is not None else config.SESSION_FILE
    if not path.exists():
        return {"status": "missing", "remain_min": None}
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        ls = (d.get("origins") or [{}])[0].get("localStorage", [])
        tok = next((x.get("value") for x in ls if x.get("name") == "token"), None)
        if not tok:
            return {"status": "expired", "remain_min": 0}
        exp = _jwt_exp(tok)
        if exp is None:
            return {"status": "valid", "remain_min": None}  # 无法解析, 不误判
        remain = (exp - time.time()) / 60.0
        if remain <= 0:
            return {"status": "expired", "remain_min": remain}
        return {"status": "valid", "remain_min": remain}
    except Exception:
        return {"status": "valid", "remain_min": None}  # 读取异常不误判


def _jwt_exp(token: str):
    try:
        parts = token.split(".")
        if len(parts) < 2:
            return None
        payload = parts[1] + "=" * (-len(parts[1]) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload))
        return data.get("exp")
    except Exception:
        return None


def save_session(ctx) -> bool:
    """保存当前上下文会话到 session.json"""
    try:
        ctx.storage_state(path=str(config.SESSION_FILE))
        return True
    except Exception:
        return False