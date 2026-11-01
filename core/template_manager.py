# -*- coding: utf-8 -*-
"""模板目录：templates/ 下的 *.xlsx 即模板（去注册制，无 index.json）。
设计文档: docs/ARCHITECTURE.md 板块五（模板）。
职责: 扫描模板文件夹供 GUI 下拉框使用 + 按名称取路径。
"""
from core import config


def list_templates() -> list:
    """返回 [{name, path}]：templates/ 下的 *.xlsx（排除 ~$ 锁文件）。"""
    d = config.MANAGED_TEMPLATES_DIR
    if not d.exists():
        return []
    out = []
    for p in sorted(d.glob("*.xlsx")):
        if p.name.startswith("~$"):
            continue
        out.append({"name": p.stem, "path": str(p)})
    return out


def get_path(name):
    """按模板名取路径（templates/<name>.xlsx）；不存在返回 None。"""
    if not name or name == "（无模板）":
        return None
    p = config.MANAGED_TEMPLATES_DIR / f"{name}.xlsx"
    return p if p.exists() else None
