# -*- coding: utf-8 -*-
"""路径常量与配置加载
设计文档: docs/ARCHITECTURE.md 板块二（配置与路径）
职责: BASE_DIR 双模式(源码/打包)、data/output/templates 路径、平台URL、模板路径、
     站点地图读写。新增功能需在此加路径/URL 常量。
"""
import json
import sys
from pathlib import Path

# PyInstaller 打包后用 exe 所在目录作为 BASE_DIR（模板/data/output 都在 exe 同级），
# 开发模式用项目根目录。
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parents[1]

DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "output"
BROWSERS_DIR = BASE_DIR / "browsers"          # 外置 Playwright 浏览器目录
ICON_FILE = BASE_DIR / "AutoBankConfirmation.ico"  # 程序图标
SITE_MAP_FILE = DATA_DIR / "site_map.json"
SESSION_FILE = DATA_DIR / "session.json"
SESSIONS_DIR = DATA_DIR / "sessions"          # 多账号各自独立的会话文件目录
ACCOUNTS_FILE = DATA_DIR / "accounts.json"    # 多账号注册表（模板绑定 + 会话路径）
TOKEN_FILE = DATA_DIR / "token.txt"
RECORDED_STEPS_FILE = DATA_DIR / "recorded_dispatch_steps.json"
LOG_DIR = DATA_DIR / "logs"
ATTACH_DIR = OUTPUT_DIR / "attachments"
DOWNLOAD_DIR = OUTPUT_DIR / "批量下载"        # 按公司归档的下载根目录
DOWNLOAD_STATE_FILE = DATA_DIR / "download_state.json"  # 下载状态标记(增量)

SITE = "https://bpbc.china-cba.net/"
LOGIN_URL = SITE + "#/login"

# 制函模板路径（两种制函方式各自指向对应模板）
TEMPLATES_DIR = BASE_DIR / "templates"
DISPATCH_TEMPLATE = TEMPLATES_DIR / "发函清单模板.xlsx"   # 函证制作(单个)/逐条制函
BATCH_MAKE_TEMPLATE = TEMPLATES_DIR / "批量制函模板.xlsx"  # 批量制函(一窗口多函证)
COMPANY_LIST_TEMPLATE = TEMPLATES_DIR / "公司清单模板.xlsx"  # 批量下载(公司清单)
MANAGED_TEMPLATES_DIR = TEMPLATES_DIR  # 模板管理目录（用户管理的模板注册到根目录 templates/）


def ensure_dirs():
    for d in (DATA_DIR, OUTPUT_DIR, LOG_DIR, ATTACH_DIR, SESSIONS_DIR):
        d.mkdir(parents=True, exist_ok=True)


def load_site_map() -> dict:
    if not SITE_MAP_FILE.exists():
        return {}
    with open(SITE_MAP_FILE, encoding="utf-8") as f:
        return json.load(f)


def save_site_map(data: dict):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(SITE_MAP_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)