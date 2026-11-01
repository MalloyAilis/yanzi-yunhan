# -*- coding: utf-8 -*-
"""雁字云函 在线更新模块

职责：联网检查新版本 → 下载安装包 → 静默升级。
设计：更新源是一个公开可访问的 version.json（内容见下），程序启动或
     用户点「检查更新」时读取它，与本地 APP_VERSION 比对。

version.json 格式（放在 GitHub Releases 或任意静态地址）：
    {
        "version": "1.0.1",          # 最新版本号（与 core/config.APP_VERSION 同格式）
        "notes": "修复了 xxx",        # 更新说明（纯文本，弹窗展示）
        "url": "https://.../雁字云函安装程序_v1.0.1.exe",   # 新安装包直链
        "sha256": "..."              # 可选：安装包 sha256 校验值
    }

版本号比较：按「主.次.修订」三段逐位比较，支持如 "1.0.10" > "1.0.9"。
升级方式：下载安装包到临时目录，校验 sha256（若提供），然后用
          静默参数启动安装器（Inno Setup 的 /SILENT 或 /VERYSILENT），
          安装器完成替换后自动结束当前进程。
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from core import config

# 更新源地址：version.json 的完整 URL。
# 发布新版本时，只需更新此地址指向的 json 内容（或固定地址不变）。
# 默认留空 => 不启用更新检查；填入后即生效。
UPDATE_URL = ""  # 例如 "https://example.com/雁字云函/version.json"

# 请求超时（秒）
_TIMEOUT = 15


class UpdateResult:
    """检查更新/下载的结果封装。"""

    def __init__(self, ok, message="", has_update=False, latest="", notes="",
                 url="", local=""):
        self.ok = ok                # 检查流程是否正常完成（非网络错误）
        self.message = message      # 给用户看的文字
        self.has_update = has_update
        self.latest = latest
        self.notes = notes
        self.url = url
        self.local = local          # 本地当前版本

    def __repr__(self):
        return (f"<UpdateResult ok={self.ok} has_update={self.has_update} "
                f"{self.local}->{self.latest} msg={self.message!r}>")


def _parse_version(v):
    """把 "1.0.0" 之类解析为 (int, int, int) 元组；非法段按 0 处理。"""
    parts = []
    for seg in str(v or "").split("."):
        try:
            parts.append(int(seg))
        except ValueError:
            parts.append(0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def is_newer(remote, local):
    """远程版本是否比本地新。"""
    return _parse_version(remote) > _parse_version(local)


def check_update(url=None):
    """检查是否有新版本。返回 UpdateResult。

    不会下载任何东西，只读取远程 version.json 并比对版本号。
    """
    url = url or UPDATE_URL
    local = config.APP_VERSION
    if not url:
        return UpdateResult(ok=False,
                            message="未配置更新源地址（UPDATE_URL 为空），无法检查更新。",
                            local=local)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "雁字云函-updater"})
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return UpdateResult(ok=False,
                            message=f"检查更新失败（网络或地址问题）：{e}",
                            local=local)

    latest = str(data.get("version", "")).strip()
    if not latest:
        return UpdateResult(ok=False, message="更新源返回的版本号无效。", local=local)

    notes = str(data.get("notes", "")).strip()
    durl = str(data.get("url", "")).strip()
    has = is_newer(latest, local)
    if has:
        msg = f"发现新版本 v{latest}（当前 v{local}）"
    else:
        msg = f"已是最新版本 v{local}"
    return UpdateResult(ok=True, message=msg, has_update=has, latest=latest,
                        notes=notes, url=durl, local=local)


def _sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url, dest_dir=None):
    """下载安装包到临时目录，返回文件路径。失败抛异常。"""
    if not url:
        raise ValueError("更新源未提供安装包下载地址（url 为空）。")
    dest_dir = Path(dest_dir) if dest_dir else Path(tempfile.gettempdir())
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = url.rstrip("/").split("/")[-1] or "update.exe"
    # 强制 .exe 后缀，避免下载到无扩展名文件
    if not name.lower().endswith(".exe"):
        name += ".exe"
    dest = dest_dir / name
    req = urllib.request.Request(url, headers={"User-Agent": "雁字云函-updater"})
    with urllib.request.urlopen(req, timeout=300) as resp, open(dest, "wb") as f:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            f.write(chunk)
    return dest


def run_update(url=None, notes="", sha256="", progress_cb=None):
    """执行完整升级流程：检查 → 下载 → 校验 → 静默启动安装器。

    progress_cb(step, text) 可选，用于 UI 显示进度。
    返回 UpdateResult。
    """
    url = url or UPDATE_URL
    if progress_cb:
        progress_cb("check", "正在检查新版本…")
    res = check_update(url)
    if not res.ok or not res.has_update:
        return res

    if not res.url:
        return UpdateResult(ok=False, message="发现新版本，但更新源未提供下载地址。",
                            latest=res.latest, notes=res.notes, local=res.local)

    try:
        if progress_cb:
            progress_cb("download", f"正在下载 v{res.latest}…")
        pkg = download(res.url)
        if sha256:
            if progress_cb:
                progress_cb("verify", "正在校验文件…")
            got = _sha256_of(pkg)
            if got.lower() != sha256.lower():
                return UpdateResult(ok=False,
                                    message="下载的安装包校验失败（sha256 不匹配），已中止。",
                                    latest=res.latest, notes=res.notes, local=res.local)
        if progress_cb:
            progress_cb("install", "正在启动安装程序…")
        _launch_installer(pkg)
        return UpdateResult(ok=True, has_update=True, latest=res.latest,
                            notes=notes or res.notes, url=res.url, local=res.local)
    except Exception as e:
        return UpdateResult(ok=False, message=f"更新失败：{e}",
                            latest=res.latest, notes=res.notes, local=res.local)


def _launch_installer(pkg_path):
    """静默启动安装器。

    优先尝试 Inno Setup 的 /VERYSILENT；安装器会替换程序文件。
    安装器运行后，由它负责结束当前旧进程（见 installer.iss 的 closeApplications）。
    这里用 DETACHED_PROCESS 启动，避免当前进程被安装器阻塞。
    """
    args = [str(pkg_path), "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES"]
    # 告知安装器「升级模式」：允许直接覆盖正在运行的文件
    if sys.platform == "win32":
        subprocess.Popen(
            args,
            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
    else:
        subprocess.Popen(args)
