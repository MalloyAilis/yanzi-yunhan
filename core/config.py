# -*- coding: utf-8 -*-
"""路径常量与配置加载
职责: BASE_DIR 双模式(源码/打包)、data/output/templates 路径、平台URL、模板路径、
     站点地图读写。新增功能需在此加路径/URL 常量。
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

# PyInstaller 打包后用 exe 所在目录作为 BASE_DIR（模板/私钥/图标都在 exe 同级），
# 开发模式用项目根目录。
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parents[1]

# ---- 应用元信息（用于版本管理 / 打包 / 更新检查）----
APP_NAME = "雁字云函"
APP_VERSION = "2.0.3"

# ---- 用户设置持久化（自定义数据根目录）----
# settings.json 固定放在 Windows 用户目录 %LOCALAPPDATA%\雁字云函\ 下（总是可写，
# 独立于数据根目录，避免循环依赖与 Program Files 只读问题）。
# 存 {"data_dir": "D:/xxx"}。用户在设置面板里可改，改后需重启生效。
def _resolve_settings_dir() -> Path:
    if getattr(sys, "frozen", False):
        base = os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / APP_NAME
    # 开发模式/无 LOCALAPPDATA：用项目根目录
    return BASE_DIR


SETTINGS_DIR = _resolve_settings_dir()
SETTINGS_FILE = SETTINGS_DIR / "settings.json"
# 安装目录记录（程序启动时写入，升级器读它给安装包传 /DIR=）
INSTALL_DIR_FILE = SETTINGS_DIR / "install_dir.txt"


def load_settings() -> dict:
    """读取用户设置；文件不存在或损坏时返回空 dict。"""
    try:
        if SETTINGS_FILE.exists():
            with open(SETTINGS_FILE, encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        pass
    return {}


def save_settings(data: dict) -> bool:
    """写入用户设置（原子：先写临时文件再替换，避免写一半损坏）。"""
    try:
        SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = SETTINGS_FILE.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        tmp.replace(SETTINGS_FILE)
        return True
    except Exception:
        return False


# ---- 安装目录记录（供静默在线升级用）----
# 为什么需要：安装器默认装到 Program Files，而用户当初可能改到了 D 盘。
# 静默升级（/SILENT）不会弹出目录选择页，若不显式传 /DIR=，就会装到默认路径，
# 结果是新旧两份并存、快捷方式指向旧版。所以每次启动把当前 BASE_DIR 记下来，
# 升级时 core/updater.py 读到它并回传给安装器。
def record_install_dir() -> Path | None:
    """记录当前程序所在目录（仅打包运行时有意义；源码模式不写）。"""
    if not getattr(sys, "frozen", False):
        return None
    try:
        SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
        INSTALL_DIR_FILE.write_text(str(BASE_DIR), encoding="utf-8")
        return BASE_DIR
    except Exception:
        return None


def load_install_dir() -> Path | None:
    """读取上次记录的安装目录；未记录或目录已不存在时返回 None。"""
    try:
        if INSTALL_DIR_FILE.exists():
            v = INSTALL_DIR_FILE.read_text(encoding="utf-8").strip()
            if v and Path(v).is_dir():
                return Path(v)
    except Exception:
        pass
    return None


# ---- 用户数据目录（与程序文件分离，可写）----
# 正规软件做法：程序文件只读放在安装目录，用户数据（登录态/下载结果/解密产物）
# 放到每个 Windows 用户独立的位置，避免装到 Program Files 后因只读而报错，
# 也避免卸载时误删用户数据。
# 优先级：
#   1. 环境变量 YANZI_DATA_DIR（调试/便携场景）
#   2. 安装向导写入的 data_dir.txt（安装目录下，用户安装时选择的数据目录）
#   3. 设置面板 settings.json 的自定义 data_dir
#   4. 默认 %LOCALAPPDATA%\雁字云函（打包）/ 项目根目录（开发）
def _read_data_dir_txt() -> Path | None:
    """读取安装向导写入的数据目录（安装目录下 data_dir.txt）。"""
    try:
        p = BASE_DIR / "data_dir.txt"
        if p.exists():
            v = p.read_text(encoding="utf-8").strip()
            if v:
                return Path(v)
    except Exception:
        pass
    return None


def _resolve_data_dir() -> Path:
    override = os.environ.get("YANZI_DATA_DIR")
    if override:
        return Path(override)
    installed = _read_data_dir_txt()
    if installed:
        return installed
    # 用户在设置面板指定的数据根目录（模板/output/解密函证 都放它下面）
    custom = load_settings().get("data_dir")
    if custom and str(custom).strip():
        return Path(str(custom).strip())
    if getattr(sys, "frozen", False):
        # 打包模式：%LOCALAPPDATA%\雁字云函（Windows 标准用户数据目录）
        base = os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / APP_NAME
        return BASE_DIR / "data"
    # 开发模式：项目根目录，保持原有行为
    return BASE_DIR

DATA_HOME = _resolve_data_dir()

DATA_DIR = DATA_HOME / "data"
OUTPUT_DIR = DATA_HOME / "output"
BROWSERS_DIR = BASE_DIR / "browsers"          # 旧分发包外置浏览器目录（兼容保留，可选）
# 现在优先调用系统已安装的 Chrome/Edge（core/browser.py 自动探测），
# 换机/分发不再需要该目录；存在时仍可作为回退候选之一。
ICON_FILE = BASE_DIR / "code.ico"  # 程序图标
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
TEST_MODE_FILE = DATA_DIR / "test_mode.json"            # 测试模式状态（{enabled, serials}，serial 为测试期函证编号清单）

SITE = "https://bpbc.china-cba.net/"
LOGIN_URL = SITE + "#/login"

# ---- 函证解密（国密 SM2/SM4/SM3，纯 Python 实现）----
# 集成方式：GUI「函证解密」标签页内置解密引擎，批量自动化解密平台加密包。
# 私钥位于程序根目录 privateKey.pri，请勿移动或删改。
ENCDEC_PRIKEY = BASE_DIR / "privateKey.pri"           # 本机构私钥（解密用，勿外发）
ENCDEC_DECRYPT_DIR = DATA_HOME / "解密函证"             # 解密产物输出目录（用户数据，随 DATA_HOME）

# 制函模板路径（两种制函方式各自指向对应模板）
# 模板目录跟随数据根目录（DATA_HOME），与 output/解密函证 统一存放；
# 内置模板（发函清单/批量制函/公司清单）随程序分发在 BASE_DIR/templates，
# 首次运行由 _ensure_builtin_templates() 复制到 DATA_HOME/templates。
TEMPLATES_DIR = DATA_HOME / "templates"
_BUILTIN_TEMPLATES_DIR = BASE_DIR / "templates"          # 随程序分发内置模板（只读来源）
DISPATCH_TEMPLATE = TEMPLATES_DIR / "发函清单模板.xlsx"   # 函证制作(单个)/逐条制函
BATCH_MAKE_TEMPLATE = TEMPLATES_DIR / "批量制函模板.xlsx"  # 批量制函(一窗口多函证)
COMPANY_LIST_TEMPLATE = TEMPLATES_DIR / "公司清单模板.xlsx"  # 批量下载(公司清单)
MANAGED_TEMPLATES_DIR = TEMPLATES_DIR  # 模板管理目录（用户管理的模板注册到根目录 templates/）


def ensure_builtin_templates() -> None:
    """首次运行：把内置模板从 BASE_DIR/templates 复制到 DATA_HOME/templates（不覆盖已有）。

    仅当内置来源目录存在且目标目录缺文件时补全；用户已建/已改的模板不覆盖。
    """
    try:
        if not _BUILTIN_TEMPLATES_DIR.exists():
            return
        TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
        for src in _BUILTIN_TEMPLATES_DIR.glob("*.xlsx"):
            if src.name.startswith("~$"):          # 跳过 Excel 临时锁文件
                continue
            dst = TEMPLATES_DIR / src.name
            if not dst.exists():
                import shutil
                shutil.copy2(src, dst)
    except Exception:
        pass

# 平台接口常量
# SM4 密钥：硬编码在前端 bundle 中（公开、非机密；ECB 确定性加密），仅用于批量制函接口
# 的银行账号字段加密（#ENC# 前缀）。前端换版可能轮换此 key，届时 API 直连会失败，
# 可切回「浏览器模拟」路径（加密由前端自行完成）。
SM4_KEY = "7ab9b04576e6a1490ce210232f312c1c"

# 平台「函证管理」→「状态」筛选项（该控件是**多选**，渲染成带 × 的 tag）。
# 注意：平台默认选中「待提交(事务所)」，而该视图在很多账号下是空的；
# 若不清掉这个 tag，按「公司名称」等条件查询会一条都查不到（批量下载踩过这个坑）。
# 状态文案以平台为准，抄错一个字就会匹配不上（曾把「待验收」误记成「待验证」）。
CONFIRM_STATUSES = [
    "待提交(事务所)", "待审核(事务所)", "待授权", "待处理",
    "待提交(银行)", "待审核(银行)", "待验收", "验收通过",
    "验收不通过", "待参数校验", "验收超期", "平台校验不通过",
    "转发失败", "参数校验不通过", "已撤销", "已退回",
    "授权超期", "授权不通过", "制函失败",
]
STATUS_ANY = "不限（全部状态）"   # 界面用：表示清空状态筛选，不限制状态

# 批量下载固定的状态：先叉掉平台默认的「待提交」，再选中它。
# 「操作」列里只有该状态的行才带下载入口，其它状态点了会被平台拒绝。
DOWNLOAD_STATUSES = ["待验收"]


def ensure_dirs():
    for d in (DATA_DIR, OUTPUT_DIR, LOG_DIR, ATTACH_DIR, SESSIONS_DIR):
        d.mkdir(parents=True, exist_ok=True)
    ensure_builtin_templates()


def next_dated_path(directory, prefix, ext=".xlsx") -> Path:
    """返回「当天第 N 个」尚未占用的输出路径：<directory>/<prefix>_YYYYMMDD_NN<ext>

    这是「生成文件不覆盖」的统一实现：永远返回一个当前不存在的路径，
    序号按天重置（当天第 1、2、3… 个）。ext 传 "" 时用于目录。
    调用方直接用该返回值写文件即可，不会覆盖任何已有产物。
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d")
    n = 1
    while True:
        candidate = directory / f"{prefix}_{stamp}_{n:02d}{ext}"
        if not candidate.exists():
            return candidate
        n += 1


# ---- 名称比对（平台会把「被审计企业」中间字符打码，比对前必须归一化）----
def normalize_name(text) -> str:
    """企业/公司名称归一化：去掉所有空白与平台打码用的星号。

    平台列表接口返回的例子：示例企业有限公司 → 示例企业***有限公司
    所以拿模板里的全名去和平台文本做等值比较永远不成立。
    """
    return "".join(str(text or "").replace("*", "").split())


def name_matches(template_name, platform_text) -> bool:
    """判断两个名称是否指向同一实体（容错平台打码）。

    平台返回的打码名去星后是「全名的子序列」：示例企业***有限公司 去星 =>
    示例企业有限公司，它按顺序都能在 示例企业有限公司 里找到。

    判定顺序：归一化相等 → 互相包含 → 双向子序列。
    所有「非等值」判定都要求**较短一方不少于 3 个字**，否则像 "贵" 这种单字残片
    会误命中任意含「贵」的名称。
    """
    a = normalize_name(template_name)
    b = normalize_name(platform_text)
    if not a or not b:
        return False
    if a == b:
        return True

    def _subseq(short, long):
        it = iter(long)
        return all(ch in it for ch in short)

    if len(b) >= 3 and (b in a or _subseq(b, a)):
        return True
    if len(a) >= 3 and (a in b or _subseq(a, b)):
        return True
    return False


def load_site_map() -> dict:
    if not SITE_MAP_FILE.exists():
        return {}
    with open(SITE_MAP_FILE, encoding="utf-8") as f:
        return json.load(f)


def save_site_map(data: dict):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(SITE_MAP_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)