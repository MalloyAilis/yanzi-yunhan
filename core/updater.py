# -*- coding: utf-8 -*-
"""雁字云函 在线更新模块

职责：检查新版本 → 下载安装包 → 校验 → 拉起安装器静默升级。

更新源（GitHub Releases）：
    GET https://api.github.com/repos/{owner}/{repo}/releases/latest
    返回 JSON 中取三类信息：
        tag_name              -> 版本号（"v2.0.2" 去掉前缀得 "2.0.2"）
        body                  -> 更新说明（Markdown，弹窗里原样展示）
        assets[].browser_download_url -> 安装包直链
        assets[].size / digest -> 大小 / sha256（digest 形如 "sha256:xxx"，可能缺失）

升级流程（对应 GUI「设置 → 软件更新 → 立即更新」）：
    1. check_update()  比对远程 tag 与 core.config.APP_VERSION
    2. run_update()    下载到临时目录（回调百分比）→ 校验 → 启动安装器
    3. 安装器以 /SILENT 运行（有进度条、无问答），GUI 随即退出，安装器覆写文件
    4. 安装完后由 installer.iss 的 [Run] 段以「原用户权限」重新拉起新版本

两个容易踩的点（本模块已处理）：
  * 静默升级必须把「原安装目录」回传给安装器（/DIR=），否则装到
    Program Files 默认路径，用户原装 D 盘的会变成两份并存。
    原安装目录由 core.config.record_install_dir() 在程序启动时记录。
  * 升级时要覆盖被当前进程占用的 exe/dll，GUI 必须在启动安装器后立刻退出，
    同时安装器用 /CLOSEAPPLICATIONS 兜底强关残留进程。
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from core import config

# ---- 更新源 ----
GITHUB_OWNER = "MalloyAilis"
GITHUB_REPO = "yanzi-yunhan"
RELEASES_API = (f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}"
                f"/releases/latest")
RELEASE_PAGE = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
# 安装包文件名前缀（英文名，GitHub 会截断中文 asset 名）
ASSET_PREFIX = "YanziYunhan_Setup"

_TIMEOUT = 15            # 接口请求超时（秒）
_DOWNLOAD_TIMEOUT = 600  # 安装包下载超时（秒），40MB 在慢网下需要留足
_UA = "YanziYunhan-Updater"
_NOTES_LIMIT = 1500      # 更新说明展示上限（字符），超出截断


class UpdateResult:
    """检查更新/下载的结果封装。"""

    def __init__(self, ok, message="", has_update=False, latest="", notes="",
                 url="", local="", size=0, sha256=""):
        self.ok = ok                # 流程是否正常完成（非网络/逻辑错误）
        self.message = message      # 给用户看的一句话
        self.has_update = has_update
        self.latest = latest
        self.notes = notes
        self.url = url              # 安装包直链
        self.local = local          # 本地当前版本
        self.size = size            # 安装包字节数（0=未知，用于下载后校验）
        self.sha256 = sha256        # 安装包 sha256（空=不校验）

    def __repr__(self):
        return (f"<UpdateResult ok={self.ok} has_update={self.has_update} "
                f"{self.local}->{self.latest} msg={self.message!r}>")


# ---------- 基础工具 ----------

def _parse_version(v):
    """把 "2.0.2" 解析为 (2, 0, 2)；非法段按 0 处理，缺段补 0。"""
    parts = []
    for seg in str(v or "").strip().lstrip("vV").split("."):
        try:
            parts.append(int(seg))
        except ValueError:
            parts.append(0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def is_newer(remote, local):
    """远程版本是否比本地新（按三段数值比较，2.0.10 > 2.0.9）。"""
    return _parse_version(remote) > _parse_version(local)


def _get_json(url):
    """GET 一个 JSON 接口；失败抛异常（HTTPError 原样抛出便于区分状态码）。"""
    req = urllib.request.Request(url, headers={
        "User-Agent": _UA,
        "Accept": "application/vnd.github+json",
    })
    with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _pick_asset(assets):
    """从 release 的 assets 里挑出安装包，返回 (url, size, sha256)。

    优先匹配 ASSET_PREFIX 开头且 .exe 结尾的；都不匹配则退回任一带 .exe 的。
    """
    exes = [a for a in (assets or []) if str(a.get("name", "")).lower().endswith(".exe")]
    if not exes:
        return "", 0, ""
    preferred = [a for a in exes if str(a.get("name", "")).startswith(ASSET_PREFIX)]
    asset = (preferred or exes)[0]
    digest = str(asset.get("digest") or "")
    sha = digest.split(":", 1)[1] if digest.lower().startswith("sha256:") else ""
    return (str(asset.get("browser_download_url") or ""),
            int(asset.get("size") or 0), sha)


def _sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------- 检查更新 ----------

def check_update(api_url=None):
    """联网检查是否有新版本，不下载任何东西。返回 UpdateResult。"""
    local = config.APP_VERSION
    api = api_url or RELEASES_API
    try:
        data = _get_json(api)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return UpdateResult(
                ok=False, local=local,
                message=("更新源不可用（未找到发布版本）。\n"
                         "仓库可能尚未公开，或还没有发布过 Release。"))
        return UpdateResult(ok=False, local=local,
                            message=f"检查更新失败（HTTP {e.code}）。\n"
                                    f"可手动访问 {RELEASE_PAGE} 下载。")
    except Exception as e:
        return UpdateResult(
            ok=False, local=local,
            message=(f"检查更新失败（网络问题）：{e}\n\n"
                     f"可手动访问 {RELEASE_PAGE} 下载最新版。"))

    tag = str(data.get("tag_name") or data.get("name") or "").strip()
    if not tag:
        return UpdateResult(ok=False, local=local,
                            message="更新源返回的版本号无效。")

    latest = tag.lstrip("vV")
    notes = str(data.get("body") or "").strip()
    if len(notes) > _NOTES_LIMIT:
        notes = notes[:_NOTES_LIMIT].rstrip() + "\n…"
    url, size, sha = _pick_asset(data.get("assets"))
    has = is_newer(latest, local)

    msg = (f"发现新版本 v{latest}（当前 v{local}）" if has
           else f"已是最新版本 v{local}")
    return UpdateResult(ok=True, message=msg, has_update=has, latest=latest,
                        notes=notes, url=url, local=local, size=size, sha256=sha)


# ---------- 下载 ----------

def download(url, dest_dir=None, progress_cb=None, expect_size=0):
    """下载安装包到临时目录并返回路径。失败抛异常。

    progress_cb(done_bytes, total_bytes) 可选；total 为 0 表示服务端未给长度。
    """
    if not url:
        raise ValueError("更新源未提供安装包下载地址。")
    dest_dir = Path(dest_dir) if dest_dir else Path(tempfile.gettempdir())
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = url.split("?")[0].rstrip("/").split("/")[-1] or "update.exe"
    if not name.lower().endswith(".exe"):
        name += ".exe"
    dest = dest_dir / name

    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    with urllib.request.urlopen(req, timeout=_DOWNLOAD_TIMEOUT) as resp:
        total = int(resp.headers.get("Content-Length") or 0) or int(expect_size or 0)
        done = 0
        with open(dest, "wb") as f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress_cb:
                    progress_cb(done, total)
    return dest


# ---------- 启动安装器 ----------

def _launch_installer(pkg_path):
    """以 /SILENT 启动安装器（有进度条、无问答），并回传原安装目录。

    用独立进程启动，避免被安装器阻塞；随后 GUI 会立刻退出以释放文件占用。
    """
    log_path = Path(tempfile.gettempdir()) / "雁字云函_升级.log"
    parts = [
        f'"{pkg_path}"',
        "/SILENT",              # 显示进度条，但不弹任何问题
        "/NORESTART",
        "/SUPPRESSMSGBOXES",
        "/CLOSEAPPLICATIONS",   # 兜底：强关仍占用文件的旧进程
        f'/LOG="{log_path}"',
    ]
    # 关键：装回用户原来的目录。没有这一步静默升级会落到 Program Files 默认路径。
    inst = config.load_install_dir()
    if inst:
        parts.append(f'/DIR="{inst}"')
    cmd = " ".join(parts)
    flags = 0
    if sys.platform == "win32":
        flags = (getattr(subprocess, "DETACHED_PROCESS", 0)
                 | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    subprocess.Popen(cmd, creationflags=flags, close_fds=True)


# ---------- 完整升级流程 ----------

def run_update(progress_cb=None, result=None):
    """执行完整升级：检查 → 下载 → 校验 → 启动安装器。返回 UpdateResult。

    progress_cb(text, percent) 可选；percent 为 None 表示不确定进度。
    result 可选：传入 check_update 的结果可省一次接口请求。
    """
    def emit(text, percent=None):
        if progress_cb:
            try:
                progress_cb(text, percent)
            except Exception:
                pass

    if result is None:
        emit("正在检查新版本…")
        result = check_update()
    if not result.ok:
        return result
    if not result.has_update:
        return result
    if not result.url:
        return UpdateResult(ok=False, local=result.local, latest=result.latest,
                            message="发现新版本，但该版本没有附带安装包。\n"
                                    f"可手动访问 {RELEASE_PAGE} 下载。")

    emit(f"正在下载 v{result.latest}…", 0)
    try:
        last_pct = [-1]

        def _on_bytes(done, total):
            if total > 0:
                pct = int(done * 100 / total)
                if pct != last_pct[0]:
                    last_pct[0] = pct
                    emit(f"正在下载 v{result.latest}… {pct}%（{done // 1048576}MB"
                         f"/{total // 1048576}MB）", pct)
            else:
                emit(f"正在下载 v{result.latest}… {done // 1048576}MB")

        pkg = download(result.url, progress_cb=_on_bytes, expect_size=result.size)

        # 校验：优先 sha256（GitHub 新版会提供 digest），否则退回文件大小
        emit("正在校验安装包…")
        if result.sha256:
            got = _sha256_of(pkg)
            if got.lower() != result.sha256.lower():
                try:
                    pkg.unlink()
                except Exception:
                    pass
                return UpdateResult(ok=False, local=result.local, latest=result.latest,
                                    message="安装包校验失败（sha256 不匹配），已中止升级。\n"
                                            f"请手动访问 {RELEASE_PAGE} 下载。")
        elif result.size and pkg.stat().st_size != result.size:
            try:
                pkg.unlink()
            except Exception:
                pass
            return UpdateResult(ok=False, local=result.local, latest=result.latest,
                                message="安装包下载不完整（大小不符），已中止升级。\n"
                                        f"请手动访问 {RELEASE_PAGE} 下载。")

        emit("正在启动安装程序…")
        _launch_installer(pkg)
        return UpdateResult(ok=True, has_update=True, latest=result.latest,
                            notes=result.notes, url=result.url, local=result.local)
    except Exception as e:
        return UpdateResult(ok=False, local=result.local, latest=result.latest,
                            message=f"更新失败：{e}")
