# -*- coding: utf-8 -*-
"""Playwright 封装：唯一接触浏览器的模块
设计文档: docs/ARCHITECTURE.md 板块三（浏览器封装）
职责: 打开浏览器/登录会话判定(JWT exp)/弹窗处理。其余 core 模块只拿 page，
     不直接 import playwright。登录态 = localStorage token(约5分钟过期,活动续期)。

浏览器解析（2026-10-30 重写，跨电脑可移植）：
    优先调用**系统已安装**的 Google Chrome / Microsoft Edge，而不是 Playwright
    自带的 Chromium——分发/换机不再需要外置几百 MB 的 browsers/ 目录。
    解析顺序：
      1. 环境变量 BPBC_BROWSER = chrome | edge | chromium | 浏览器 exe 完整路径
      2. 本机已安装的 Chrome（channel="chrome"，Playwright 官方系统浏览器通道）
      3. 本机已安装的 Edge（channel="msedge"）
      4. 注册表/常见安装路径探测到的 chrome.exe / msedge.exe（executable_path）
      5. 外置 browsers/ 目录（旧分发包兼容，存在才用）
      6. Playwright 默认 Chromium（需 playwright install，最后兜底）
    启动失败的候选自动顺延到下一个；成功的候选记入 data/browser_choice.json，
    下次优先尝试（换机/换浏览器后自动重新探测）。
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

# 每个候选 = (launch 关键字参数, 人类可读描述)；按解析顺序排列
_LAUNCH_ARGS = ["--disable-blink-features=AutomationControlled",
                "--start-maximized",
                "--no-first-run",              # 全新机器上跳过首运行向导
                "--no-default-browser-check"]  # 跳过"设为默认浏览器"提示


# ---------------- 系统浏览器探测（Windows 注册表 + 常见路径） ----------------
def _chrome_paths() -> list[str]:
    return [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]


def _edge_paths() -> list[str]:
    return [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
    ]


def _registry_lookup(exe_name: str) -> str | None:
    """从 App Paths 注册表取浏览器完整路径（ HKCU 优先于 HKLM ）。失败返回 None。"""
    try:
        import winreg
    except ImportError:
        return None
    key_path = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}"
    for root, view in ((winreg.HKEY_CURRENT_USER, 0),
                       (winreg.HKEY_LOCAL_MACHINE, 0),
                       (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),
                       (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY)):
        try:
            with winreg.OpenKey(root, key_path, 0, winreg.KEY_READ | view) as k:
                val, _ = winreg.QueryValueEx(k, None)
                if val and Path(val).exists():
                    return str(val)
        except OSError:
            continue
    return None


def _find_installed() -> list[tuple[dict, str]]:
    """探测本机安装的 Chrome/Edge，返回候选列表（Chrome 优先）。"""
    found = []
    chrome = _registry_lookup("chrome.exe") or next(
        (p for p in _chrome_paths() if Path(p).exists()), None)
    if chrome:
        found.append(({"channel": "chrome"}, f"系统 Chrome（{chrome}）"))
    edge = _registry_lookup("msedge.exe") or next(
        (p for p in _edge_paths() if Path(p).exists()), None)
    if edge:
        found.append(({"channel": "msedge"}, f"系统 Edge（{edge}"))
    # channel 启动失败时的显式路径兜底（同一浏览器，换一种启动方式）
    if chrome:
        found.append(({"executable_path": chrome}, f"系统 Chrome 指定路径（{chrome}）"))
    if edge:
        found.append(({"executable_path": edge}, f"系统 Edge 指定路径（{edge}）"))
    return found


def _candidate_list() -> list[tuple[dict, str]]:
    """完整候选链（含环境变量覆盖、外置 browsers/ 与最终兜底）。"""
    cands: list[tuple[dict, str]] = []
    env = os.environ.get("BPBC_BROWSER", "").strip()
    if env:
        low = env.lower()
        if low == "chrome":
            cands.append(({"channel": "chrome"}, "系统 Chrome（BPBC_BROWSER 指定）"))
        elif low in ("edge", "msedge"):
            cands.append(({"channel": "msedge"}, "系统 Edge（BPBC_BROWSER 指定）"))
        elif low == "chromium":
            pass  # 显式要求用 Playwright Chromium，直接走兜底
        elif Path(env).exists() and env.lower().endswith(".exe"):
            cands.append(({"executable_path": env}, f"指定浏览器（{env}）"))
        # 非法取值忽略，静默回退自动探测
    cands.extend(_find_installed())
    if config.BROWSERS_DIR.exists():  # 旧分发包兼容：外置浏览器目录
        cands.append(({}, f"外置 Chromium（{config.BROWSERS_DIR}）"))
    cands.append(({}, "Playwright 默认 Chromium（需 playwright install）"))
    # 去重（同 kwargs 只留第一个），保持顺序
    seen, uniq = set(), []
    for kw, desc in cands:
        key = tuple(sorted(kw.items()))
        if key not in seen:
            seen.add(key)
            uniq.append((kw, desc))
    return uniq


# ---------------- 已验证候选的持久化（换机自动重探测） ----------------
def _choice_file() -> Path:
    return config.DATA_DIR / "browser_choice.json"


def _load_choice() -> dict | None:
    try:
        if _choice_file().exists():
            d = json.loads(_choice_file().read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else None
    except Exception:
        pass
    return None


def _save_choice(entry: tuple[dict, str]) -> None:
    try:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        _choice_file().write_text(json.dumps(
            {"kwargs": entry[0], "desc": entry[1],
             "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")},
            ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _choice_still_valid(saved: dict) -> bool:
    """判断缓存候选在**当前这台机器**上是否仍可用（换机自愈的核心）。

    channel 型候选（chrome/msedge）：要求对应浏览器此刻能探测到（注册表/常见路径）。
    executable_path 型候选：要求该 exe 路径在本机仍存在。
    任一条件不满足 → 视为失效，跳过缓存、重新按候选链探测。
    """
    kw = saved.get("kwargs") or {}
    ch = kw.get("channel")
    if ch == "chrome":
        return _registry_lookup("chrome.exe") is not None or any(
            Path(p).exists() for p in _chrome_paths())
    if ch == "msedge":
        return _registry_lookup("msedge.exe") is not None or any(
            Path(p).exists() for p in _edge_paths())
    ep = kw.get("executable_path")
    if ep:
        return Path(ep).exists()
    return True  # 无 channel/路径（如外置 browsers、默认 Chromium），无法前置校验，保留


def describe_browser() -> str:
    """返回将要使用的浏览器描述（GUI 启动日志用，不实际启动）。"""
    saved = _load_choice()
    if saved and saved.get("kwargs") and _choice_still_valid(saved):
        return saved.get("desc", "上次成功使用的浏览器")
    cands = _candidate_list()
    return cands[0][1] if cands else "未知"


def _launch(p, log=None):
    """按候选链依次尝试启动浏览器，成功后记住该候选。返回 (browser, desc)。"""
    saved = _load_choice()
    cands = _candidate_list()
    if saved and saved.get("kwargs") and _choice_still_valid(saved):
        # 上次验证可用且当前机器仍装有的候选提到最前（换机后自动失效、重新探测）
        first = (saved["kwargs"], saved.get("desc", "上次成功使用的浏览器"))
        cands = [first] + [c for c in cands if c[0] != saved["kwargs"]]
    last_err = None
    for kw, desc in cands:
        if config.BROWSERS_DIR.exists():
            os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(config.BROWSERS_DIR))
        try:
            browser = p.chromium.launch(headless=False, args=_LAUNCH_ARGS, **kw)
            _save_choice((kw, desc))
            if log:
                log(f"浏览器已启动：{desc}")
            return browser, desc
        except Exception as e:
            last_err = e
            if log:
                log(f"浏览器启动失败（{desc}）：{type(e).__name__}，尝试下一个候选")
    raise RuntimeError(f"所有浏览器候选均启动失败，最后错误：{last_err}")


@contextmanager
def open_browser(headless: bool = False, storage_state: str | None = None,
                 use_saved_session: bool = True, log=None):
    """打开浏览器，yield (page, context)。
    - storage_state 非 None：用指定会话
    - storage_state 为 None 且 use_saved_session=True：用已保存的 session.json
    - storage_state 为 None 且 use_saved_session=False：干净会话（登录用，
      避免过期 token 触发平台自动跳转导致 is_logged_in 误判）
    - log：可选回调，用于把浏览器解析/回退过程打到 GUI 日志
    视口跟随真实窗口（no_viewport + --start-maximized），不再写死尺寸——
    有显示缩放的机器上写死视口会被等比放大到超出屏幕，导致页面被裁切。
    headless 参数保留兼容旧调用；系统 Chrome/Edge 一律有头启动（登录/验证码
    需要人工参与，且真实浏览器指纹更不容易被平台风控识别）。"""
    if storage_state is not None:
        state = storage_state
    elif use_saved_session and config.SESSION_FILE.exists():
        state = str(config.SESSION_FILE)
    else:
        state = None
    with sync_playwright() as p:
        browser, _desc = _launch(p, log=log)
        # no_viewport 让页面视口跟随真实窗口；与 viewport 不能同时设置
        ctx = browser.new_context(
            storage_state=state,
            no_viewport=True,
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
    _fit_page(page)


# 页面横向溢出自适应：中小屏电脑上若内容宽于视口（右侧按钮/步骤被挤出可视区），
# 对 <html> 施加等比 zoom（限 0.6~1.0）使全页入框；zoom 后 scrollWidth 同步回落，
# 不留横向滚动条。两级检测：
#   1) html/documentElement 级溢出（整页超宽）；
#   2) 内层内容容器溢出（页面级不报数、但内容区需要横向滚动才看到右侧按键——
#      实测“单个制作”页 1280px 固定宽 stepCon 即此形态，1366 视口出现底部横向滚动条）。
# 排除 .el-table 内部（数据表格横向滚动属正常 UX，且固定右列的按键本来就可见）。
# 阈值 8px 防抖动。只收口在 goto，异常绝不向上抛。
_FIT_JS = """
() => {
    try {
        const d = document.documentElement;
        if (!d) return 1;
        d.style.zoom = '';
        const vw = d.clientWidth;
        let need = d.scrollWidth;
        const els = document.querySelectorAll('div,main,section');
        const cap = Math.min(els.length, 800);
        for (let i = 0; i < cap; i++) {
            const el = els[i];
            let cls = el.className || '';
            if (cls.baseVal !== undefined) cls = cls.baseVal;
            if (typeof cls !== 'string') continue;
            if (cls.indexOf('el-table') !== -1 || cls.indexOf('el-popper') !== -1) continue;
            if (el.scrollWidth - el.clientWidth > 8) {
                const r = el.getBoundingClientRect();
                need = Math.max(need, Math.max(0, Math.round(r.left)) + el.scrollWidth);
            }
        }
        if (need > vw + 8) {
            const k = Math.min(1, Math.max(0.6, vw / need));
            d.style.zoom = k;
            return k;
        }
        return 1;
    } catch (e) { return 1; }
}
"""


def _fit_page(page: Page):
    try:
        k = page.evaluate(_FIT_JS)
        if k and k < 1:
            time.sleep(0.5)  # 缩放后短暂等待重排
    except Exception:
        pass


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
        return {"status": "invalid", "remain_min": None}  # 会话文件损坏/不可读，不误判为有效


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