# -*- coding: utf-8 -*-
"""雁字云函 · 一键发布脚本

把「更新代码 + 更新 exe 上传 GitHub」两条路径自动化。

用法（在项目根目录运行）：
    .venv\\Scripts\\python.exe _dev\\release.py 代码          # 只上传代码
    .venv\\Scripts\\python.exe _dev\\release.py 打包          # 只打包 + 做安装程序
    .venv\\Scripts\\python.exe _dev\\release.py 发布          # 打包 + 上传 GitHub Release
    .venv\\Scripts\\python.exe _dev\\release.py 全部          # 代码 + 打包 + 发布 一条龙

Token 配置（避免硬编码到脚本/代码里）：
    1. 优先读环境变量 GITHUB_TOKEN
    2. 否则读项目根目录的 .github_token 文件（内容一行，就是 token）
       （该文件已在 .gitignore 中排除，不会上传）

重要约定（踩坑总结，勿违反）：
    - Release 资产文件名必须用英文（GitHub 会截断中文名）。
    - 每次发布用【新的 tag 名】；旧 tag 一旦发布即被 GitHub immutable 锁定，
      无法复用（会报 tag_name was used by an immutable release）。
    - 上传走 GitHub REST API（requests），不依赖 git push（避免代理 502）。
"""
import os
import re
import sys
import subprocess
import json
import hashlib
from pathlib import Path

try:
    import requests
except ImportError:
    print("缺少 requests 库，请先安装：.venv\\Scripts\\pip install requests")
    sys.exit(1)

# ---- 路径与常量 ----
ROOT = Path(__file__).resolve().parent.parent
CORE_CONFIG = ROOT / "core" / "config.py"
INSTALLER_ISS = ROOT / "_dev" / "installer.iss"
OUTPUT_DIR = ROOT / "_dev" / "Output"
DIST_DIR = ROOT / "dist"
GITHUB_REPO = "MalloyAilis/yanzi-yunhan"
ISCC = r"A:\Inno Setup\Inno Setup 7\ISCC.exe"

# ---- 工具函数 ----


def read_version():
    """从 core/config.py 读取 APP_VERSION。"""
    txt = CORE_CONFIG.read_text(encoding="utf-8")
    m = re.search(r'APP_VERSION\s*=\s*["\']([^"\']+)["\']', txt)
    if not m:
        raise RuntimeError("无法从 core/config.py 读取 APP_VERSION")
    return m.group(1)


def get_token():
    """读取 GitHub token：环境变量 > .github_token 文件。"""
    tok = os.environ.get("GITHUB_TOKEN", "").strip()
    if tok:
        return tok
    f = ROOT / ".github_token"
    if f.exists():
        return f.read_text(encoding="utf-8").strip()
    print("❌ 未找到 GitHub token。请任选其一：")
    print("   1. 设置环境变量 GITHUB_TOKEN")
    print("   2. 在项目根目录创建 .github_token 文件（内容一行即 token，已 gitignore）")
    sys.exit(1)


def run(cmd, cwd=None, check=True):
    """执行命令，返回 (returncode, stdout)。"""
    cwd = cwd or ROOT
    r = subprocess.run(cmd, cwd=cwd, shell=True, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        print(f"❌ 命令失败：{cmd}\n{r.stdout}\n{r.stderr}")
        sys.exit(1)
    return r


# ---- 功能 1：上传代码 ----


def push_code():
    """git add + commit + push。commit 信息从命令行参数取，否则用默认。"""
    print("\n=== 第 1 步：上传代码到 GitHub ===\n")
    run("git add -A")

    # 检查是否有变更
    r = run("git status --porcelain", check=False)
    if not r.stdout.strip():
        print("没有代码变更，跳过提交。")
        return

    msg = sys.argv[2] if len(sys.argv) > 2 else f"chore: 更新 v{read_version()}"
    run(f'git commit -m "{msg}"')
    run("git push")
    print("✅ 代码已推送。\n")


# ---- 功能 2：打包 + 安装程序 ----


def build_package():
    """PyInstaller 打包 + Inno Setup 做安装程序。"""
    ver = read_version()
    print(f"\n=== 第 2 步：打包 v{ver} ===\n")

    print("[1/2] PyInstaller 打包…")
    run(f'"{sys.executable}" "{ROOT / "_dev" / "build.py"}"')

    print("[2/2] Inno Setup 制作安装程序…")
    # 先同步 installer.iss 的版本号
    _sync_iss_version(ver)
    run(f'"{ISCC}" "{INSTALLER_ISS}"')

    # installer.iss 的 OutputBaseFilename 已改为英文名
    exe = OUTPUT_DIR / f"YanziYunhan_Setup_v{ver}.exe"
    if not exe.exists():
        print(f"❌ 未找到安装程序产物：{exe}")
        sys.exit(1)
    print(f"✅ 安装程序已生成：{exe}\n")
    return exe


def _sync_iss_version(ver):
    """把 installer.iss 里的 MyAppVersion 同步为当前版本号。"""
    txt = INSTALLER_ISS.read_text(encoding="utf-8")
    txt = re.sub(r'#define MyAppVersion\s+"[^"]*"',
                 f'#define MyAppVersion "{ver}"', txt, count=1)
    INSTALLER_ISS.write_text(txt, encoding="utf-8")


# ---- 功能 3：上传 GitHub Release ----


def publish_release(exe_path):
    """用 GitHub API 创建 Release 并上传安装程序。"""
    ver = read_version()
    token = get_token()
    print(f"\n=== 第 3 步：发布 GitHub Release v{ver} ===\n")

    api = "https://api.github.com"
    h = {"Authorization": f"token {token}",
         "Accept": "application/vnd.github+json",
         "User-Agent": "yanzi-yunhan-release"}

    # tag 名：用版本号，若被 immutable 锁定则自动递增 .0
    tag = f"v{ver}"
    create_resp = requests.post(
        f"{api}/repos/{GITHUB_REPO}/git/refs",
        headers=h,
        json={"ref": f"refs/tags/{tag}",
              "sha": _head_sha(h, api)})
    if create_resp.status_code == 422:
        # tag 被占用（可能 immutable）→ 递增
        i = 0
        while True:
            i += 1
            tag = f"v{ver}.{i}"
            r = requests.post(
                f"{api}/repos/{GITHUB_REPO}/git/refs", headers=h,
                json={"ref": f"refs/tags/{tag}", "sha": _head_sha(h, api)})
            if r.status_code == 201:
                print(f"ℹ️  v{ver} 已被锁定，改用 tag：{tag}")
                break
            if i > 20:
                print("❌ 无法创建可用 tag")
                sys.exit(1)
    elif create_resp.status_code == 201:
        pass  # tag 创建成功
    else:
        print(f"❌ 创建 tag 失败：{create_resp.status_code} {create_resp.text}")
        sys.exit(1)

    # 创建 draft release
    name = f"雁字云函 v{ver}"
    body = f"## 雁字云函 v{ver}\n\n自动发布。\n\n安装说明：下载下方安装程序，双击安装，支持自定义安装路径。"
    rel = requests.post(
        f"{api}/repos/{GITHUB_REPO}/releases", headers=h,
        json={"tag_name": tag, "target_commitish": "main",
              "name": name, "body": body, "draft": True, "prerelease": False})
    if rel.status_code != 201:
        print(f"❌ 创建 Release 失败：{rel.status_code} {rel.text}")
        sys.exit(1)
    rel_id = rel.json()["id"]
    print(f"✅ 已创建 draft Release（ID {rel_id}）")

    # 上传资产（英文文件名）
    asset_name = f"YanziYunhan_Setup_v{ver}.exe"
    up_url = f"https://uploads.github.com/repos/{GITHUB_REPO}/releases/{rel_id}/assets"
    print(f"上传安装程序（{exe_path.stat().st_size/1024/1024:.1f}MB）…")
    with open(exe_path, "rb") as f:
        up = requests.post(
            up_url, headers={**h, "Content-Type": "application/octet-stream"},
            params={"name": asset_name}, data=f)
    if up.status_code != 201:
        print(f"❌ 上传资产失败：{up.status_code} {up.text}")
        sys.exit(1)
    print(f"✅ 资产已上传：{asset_name}")

    # 发布（取消 draft）
    pub = requests.patch(
        f"{api}/repos/{GITHUB_REPO}/releases/{rel_id}",
        headers=h, json={"draft": False})
    if pub.status_code != 200:
        print(f"⚠️ 发布失败（可手动在网页点 Publish）：{pub.status_code}")
    else:
        url = pub.json().get("html_url")
        print(f"✅ Release 已发布：{url}")

    print(f"\n🎉 完成！tag={tag}，资产={asset_name}")


def _head_sha(h, api):
    """获取 main 分支 HEAD commit sha。"""
    r = requests.get(
        f"{api}/repos/{GITHUB_REPO}/git/refs/heads/main", headers=h)
    r.raise_for_status()
    return r.json()["object"]["sha"]


# ---- 入口 ----


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)
    cmd = sys.argv[1]

    if cmd == "代码":
        push_code()
    elif cmd == "打包":
        build_package()
    elif cmd == "发布":
        exe = build_package()
        publish_release(exe)
    elif cmd == "全部":
        push_code()
        exe = build_package()
        publish_release(exe)
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
