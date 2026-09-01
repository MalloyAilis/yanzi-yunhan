# -*- coding: utf-8 -*-
"""会话/token 纯逻辑处理（不接触浏览器）
设计文档: docs/ARCHITECTURE.md 板块四（会话逻辑）
职责: session.json 存在性判断 + 手动 token 存取。纯逻辑以便 pytest 无网测试。
"""
from pathlib import Path
from core import config


def has_session() -> bool:
    return config.SESSION_FILE.exists() and config.SESSION_FILE.stat().st_size > 0


def save_manual_token(token: str):
    config.TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    config.TOKEN_FILE.write_text(token.strip(), encoding="utf-8")


def load_manual_token() -> str | None:
    if not config.TOKEN_FILE.exists():
        return None
    t = config.TOKEN_FILE.read_text(encoding="utf-8").strip()
    return t or None