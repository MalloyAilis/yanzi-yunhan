# -*- coding: utf-8 -*-
"""多账号注册表管理（纯逻辑，不接触浏览器）
职责: 账号 → {会话文件路径, 模板绑定} 的 JSON 持久化到 config.ACCOUNTS_FILE。
记录结构:
{
  "账号名": {
    "session": "data/sessions/账号名.json",   # 相对 BASE_DIR 的路径字符串
    "templates": {
      "dispatch": "模板路径或null",      # 发函清单模板（逐条制函）
      "batch_make": "模板路径或null",    # 批量制函模板
      "batch_download": "模板路径或null" # 公司清单模板（批量下载）
    }
  }
}
账号名允许含中文/空格，JSON 键直接用原名（ensure_ascii=False, indent=2）。
"""
import json
from pathlib import Path

from core import config

TEMPLATE_FUNCS = {"dispatch", "batch_make", "batch_download"}


def load_accounts() -> dict:
    """读取账号注册表；文件不存在时返回 {}。"""
    if not config.ACCOUNTS_FILE.exists():
        return {}
    try:
        with open(config.ACCOUNTS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_accounts(accounts: dict) -> None:
    """将整个注册表写盘（ensure_ascii=False, indent=2）。"""
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(config.ACCOUNTS_FILE, "w", encoding="utf-8") as f:
        json.dump(accounts, f, ensure_ascii=False, indent=2)


def account_session_file(name: str) -> Path:
    """返回该账号对应的会话文件绝对路径 SESSIONS_DIR/<name>.json。"""
    return config.SESSIONS_DIR / f"{name}.json"


def add_account(name: str) -> dict:
    """创建账号记录并返回该记录。
    已存在同名账号时保留其模板绑定，仅返回现有记录（不覆盖）。
    session 指向 SESSIONS_DIR/<name>.json（相对 BASE_DIR 的路径字符串）。"""
    accounts = load_accounts()
    if name not in accounts:
        session_rel = account_session_file(name).relative_to(config.BASE_DIR).as_posix()
        accounts[name] = {
            "session": session_rel,
            "templates": {
                "dispatch": None,
                "batch_make": None,
                "batch_download": None,
            },
        }
        save_accounts(accounts)
    return accounts[name]


def remove_account(name: str) -> None:
    """从注册表删除账号记录（不删会话文件）。"""
    accounts = load_accounts()
    if name in accounts:
        del accounts[name]
        save_accounts(accounts)


def set_template(name: str, func: str, path: str) -> None:
    """绑定账号的某个功能模板。func ∈ {"dispatch","batch_make","batch_download"}。
    path 为 None/空字符串时绑定为空（null）。"""
    if func not in TEMPLATE_FUNCS:
        raise ValueError(f"未知模板功能: {func!r}，可选: {sorted(TEMPLATE_FUNCS)}")
    accounts = load_accounts()
    if name not in accounts:
        raise KeyError(f"账号不存在: {name}")
    accounts[name].setdefault("templates", {})[func] = path or None
    save_accounts(accounts)


def get_account(name: str) -> dict | None:
    """返回单个账号记录，不存在时返回 None。"""
    return load_accounts().get(name)


def account_names() -> list[str]:
    """按插入顺序返回所有账号名。"""
    return list(load_accounts().keys())