# -*- coding: utf-8 -*-
"""测试模式状态管理（开关 + 测试期函证编号清单）。

设计：测试模式开启后，本账号制作的函证编号会被记录到 test_mode.json；
关闭测试模式时按编号精确删除这些函证（替代早先按时间粗筛的方案）。

状态文件结构：
    {"enabled": false, "serials": ["函证编号1", "函证编号2", ...]}

线程安全：开启/关闭/记录均由不同线程调用，读写通过简单锁串行化，
避免制函线程写编号与主线程关开关并发覆盖。
"""
import json
import threading

from core import config

_lock = threading.Lock()

_DEFAULT = {"enabled": False, "serials": []}


def _load() -> dict:
    try:
        if config.TEST_MODE_FILE.exists():
            data = json.loads(config.TEST_MODE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("enabled", False)
                data.setdefault("serials", [])
                return data
    except Exception:
        pass
    return dict(_DEFAULT)


def _save(state: dict):
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.TEST_MODE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def is_enabled() -> bool:
    """测试模式是否开启。"""
    with _lock:
        return bool(_load().get("enabled", False))


def record_serials(serials) -> int:
    """记录制函成功的函证编号（仅测试模式开启时生效）。返回新增数量。

    serials: 可迭代的编号字符串；空值自动过滤。失败静默（不因记录影响制函结果）。
    """
    if not serials:
        return 0
    with _lock:
        state = _load()
        if not state.get("enabled", False):
            return 0
        existing = set(state.get("serials", []))
        new = [s for s in serials if s and s not in existing]
        if not new:
            return 0
        state["serials"] = state.get("serials", []) + new
        _save(state)
        return len(new)


def enable() -> dict:
    """开启测试模式，清空历史编号，返回当前状态。"""
    with _lock:
        state = {"enabled": True, "serials": []}
        _save(state)
        return state


def disable_and_take_serials() -> list:
    """关闭测试模式，返回待删除的编号清单（并清空）。"""
    with _lock:
        state = _load()
        serials = list(state.get("serials", []))
        _save({"enabled": False, "serials": []})
        return serials


def load_state() -> dict:
    """读取完整状态（供设置面板初始化开关用）。"""
    with _lock:
        return _load()
