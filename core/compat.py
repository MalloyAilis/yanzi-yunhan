# -*- coding: utf-8 -*-
"""平台兼容性自检（运行时）：核对网页前端是否变化，必要时"先同步再制函"。

原理：
- 指纹 = 站点 HTML 引用的 JS bundle 文件名（含内容哈希，平台发版即变）。
- 指纹变化时，扫描 bundle 核对 SM4 密钥是否仍存在：
  - 密钥仍在 → API 直连参数未变，可继续；并清理 API 缓存以同步最新平台数据。
  - 密钥找不到 → 前端加密已变，**改用「浏览器模拟」**（由前端自身加密，天然与平台同步）。
- 状态存 data/compat_state.json。
"""
import re
import json
import urllib.request
from datetime import datetime
from core import config

STATE_FILE = config.DATA_DIR / "compat_state.json"
_JS_RE = re.compile(r"/js/[A-Za-z0-9._-]+\.js")

# API 直接写入相关契约标记：前端变化时核对，任一处缺失即视为"写入功能可能已变"
WRITE_MARKERS = [
    "/v1/confirm/office/batchApply",  # 写入端点（batchApply）
    "applyItemVoList",               # 请求体卡片数组
    "authPayAccount",                # 账号字段（SM4 加密）
    "confirmationSysStatus",         # 状态字段
    "#ENC#",                         # 密文前缀
]


def _fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def site_fingerprint():
    """返回 (files:list[str], signature:str)：站点引用的 JS bundle 清单。"""
    html = _fetch(config.SITE)
    files = sorted(set(_JS_RE.findall(html)))
    return files, "|".join(files)


def _load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8")) or {}
        except Exception:
            return {}
    return {}


def _save_state(d: dict):
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _scan_bundles(files):
    """下载全部 bundle，核对 API 写入契约。返回 (key_ok, missing_markers)。
    key_ok: True=密钥在；False=不在；None=无法判定（未取到内容）。"""
    texts = []
    for u in files:
        url = config.SITE.rstrip("/") + u if u.startswith("/") else config.SITE + u
        try:
            texts.append(_fetch(url))
        except Exception:
            continue
    joined = "\n".join(texts)
    if not joined:
        return None, []
    key_ok = config.SM4_KEY in joined
    missing = [m for m in WRITE_MARKERS if m not in joined]
    return key_ok, missing


def _key_in_bundles(files):
    """（兼容保留）核对密钥是否仍在 bundle 中。"""
    key_ok, _ = _scan_bundles(files)
    return key_ok


def check(log=None) -> dict:
    """运行时自检。返回 {changed, key_ok, use_browser, note}；结果写入 compat_state.json。
    任何异常都不阻断业务。"""
    def _log(m):
        if log:
            log(m)

    st = _load_state()
    try:
        files, sig = site_fingerprint()
    except Exception as e:
        result = {"changed": False, "key_ok": None, "use_browser": False,
                  "note": f"无法访问站点（{type(e).__name__}），跳过自检"}
    else:
        prev = st.get("signature")
        st.update({"signature": sig, "files": files})
        if prev is None:
            result = {"changed": False, "key_ok": True, "use_browser": False,
                      "note": "已建立前端基线"}
        elif prev == sig:
            result = {"changed": False, "key_ok": True, "use_browser": False,
                      "note": "前端未变化"}
        else:
            _log("检测到平台前端有变化，正在核对 API 写入契约（端点/字段/密钥）...")
            key_ok, missing = _scan_bundles(files)
            if key_ok and not missing:
                result = {"changed": True, "key_ok": True, "use_browser": False,
                          "missing": [],
                          "note": "前端已更新，API 写入契约未变（可正常写入）"}
            else:
                parts = []
                if key_ok is False:
                    parts.append("SM4 密钥已变")
                if missing:
                    parts.append("缺少标记 " + "/".join(missing))
                if key_ok is None:
                    parts.append("无法判定（未取到 bundle）")
                use_browser = (key_ok is False) or bool(missing)
                tail = "，已同步为「浏览器模拟」" if use_browser else "（未能确认，建议浏览器模式）"
                result = {"changed": True, "key_ok": key_ok, "use_browser": use_browser,
                          "missing": missing,
                          "note": "前端已更新：" + "；".join(parts) + tail}

    st.update({"checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
               "note": result["note"], "changed": result["changed"],
               "key_ok": result["key_ok"], "use_browser": result["use_browser"],
               "missing": result.get("missing", [])})
    _save_state(st)
    return result
