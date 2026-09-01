# -*- coding: utf-8 -*-
"""站点勘察 + 操作录制
设计文档: docs/ARCHITECTURE.md 板块十一（勘察与录制）
职责: 开发辅助——页面快照/站点地图/人工操作录制。不参与运行时功能。
"""
import json
import time
from datetime import datetime
from core import config
from core import browser


def snapshot(page):
    """抓取当前页面结构快照（只读）"""
    data = {"url": page.url, "buttons": [], "inputs": [], "body": ""}
    try:
        data["buttons"] = [t.strip() for t in page.eval_on_selector_all(
            "button,.el-button", "els => els.map(e => e.innerText)") if t and t.strip()]
        data["inputs"] = [t.strip() for t in page.eval_on_selector_all(
            "input,textarea", "els => els.map(e => e.getAttribute('placeholder') || '')") if t and t.strip()]
        data["body"] = page.inner_text("body")[:3000]
    except Exception:
        pass
    return data


def build_site_map(page):
    """按已知路由抓取各页按钮/表头，生成 site_map.json"""
    routes = {
        "confirm_list": config.SITE + "#/confirm/list",
        "project_list": config.SITE + "#/projectManagement/list",
        "bank_info": config.SITE + "#/informationZone/bankInfo",
    }
    smap = {"generated_at": datetime.now().isoformat(), "pages": {}}
    for name, url in routes.items():
        browser.goto(page, url, wait=4)
        smap["pages"][name] = snapshot(page)
    config.save_site_map(smap)
    return smap


def record_dispatch_steps(page):
    """操作录制：用户在浏览器手动走一遍制函，每 3 秒记录一次页面快照"""
    steps = []
    print("== 录制模式：请在浏览器手动完成一次制函（走到'保存'为止，不要提交）==")
    print("== 录完在控制台输入 done 回车 ==")
    import threading
    stop = threading.Event()

    def _watch():
        while not stop.is_set():
            steps.append({"ts": datetime.now().isoformat(), **snapshot(page)})
            time.sleep(3)

    t = threading.Thread(target=_watch, daemon=True)
    t.start()
    try:
        input()
    finally:
        stop.set()
        t.join(timeout=5)
    keyframes = [steps[0]] if steps else []
    for s in steps[1:]:
        prev = keyframes[-1]
        if s["url"] != prev["url"] or s["body"] != prev["body"]:
            keyframes.append(s)
    config.RECORDED_STEPS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(config.RECORDED_STEPS_FILE, "w", encoding="utf-8") as f:
        json.dump(keyframes, f, ensure_ascii=False, indent=2)
    return keyframes