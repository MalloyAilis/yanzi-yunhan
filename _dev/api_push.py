# -*- coding: utf-8 -*-
"""用 GitHub API 推送本地 commit（绕过 github.com 的代理 502，走 api.github.com）。

用途：当 git push 因代理/网络问题失败时，用 API 把本地 HEAD commit 推上去。
原理：读取本地 git 的 HEAD commit，用 GitHub Git Data API 重建 blob/tree/commit，
      最后更新 main ref。
"""
import json
import subprocess
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
REPO = "MalloyAilis/yanzi-yunhan"
API = "https://api.github.com"
TOKEN = (ROOT / ".github_token").read_text(encoding="utf-8").strip()
H = {"Authorization": f"token {TOKEN}",
     "Accept": "application/vnd.github+json",
     "User-Agent": "yanzi-yunhan-push"}


def git(*args):
    r = subprocess.run(["git"] + list(args), cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"git {args} 失败: {r.stderr}")
    return r.stdout.strip()


def api_json(resp):
    if resp.status_code not in (200, 201):
        print(f"API 错误 {resp.status_code}: {resp.text[:500]}")
        sys.exit(1)
    return resp.json()


def main():
    local_head = git("rev-parse", "HEAD")
    parent = git("rev-parse", "HEAD~1")
    msg = git("log", "-1", "--format=%B")

    # 远程 main 当前 HEAD
    r = requests.get(f"{API}/repos/{REPO}/git/refs/heads/main", headers=H)
    remote_head = api_json(r)["object"]["sha"]
    print(f"本地 HEAD: {local_head}")
    print(f"本地 parent: {parent}")
    print(f"远程 HEAD: {remote_head}")

    if remote_head != parent:
        print("⚠️ 远程 HEAD 与本地 parent 不一致，可能有并发提交。")
        print("   仍将基于远程 HEAD 继续（parent 用远程 HEAD）。")
        parent = remote_head

    # 获取远程 parent 的 tree
    r = requests.get(f"{API}/repos/{REPO}/git/commits/{parent}", headers=H)
    parent_tree_sha = api_json(r)["tree"]["sha"]
    print(f"parent tree: {parent_tree_sha}")

    # 收集本地变更：相对于 parent 的 diff
    changes = {}
    # 新增/修改的文件
    out = git("diff", "--name-only", parent, local_head)
    added_modified = [p for p in out.splitlines() if p.strip()]
    # 删除的文件
    out = git("diff", "--name-only", "--diff-filter=D", parent, local_head)
    deleted = [p for p in out.splitlines() if p.strip()]

    print(f"新增/修改 {len(added_modified)} 个，删除 {len(deleted)} 个")

    # 当前 tree 的内容（从 parent tree 开始）
    r = requests.get(
        f"{API}/repos/{REPO}/git/trees/{parent_tree_sha}?recursive=1", headers=H)
    tree_entries = api_json(r).get("tree", [])
    existing = {e["path"]: e for e in tree_entries if e["type"] == "blob"}

    # 构建新 tree 的条目
    tree_items = []

    # 1) 处理删除：跳过这些路径
    deleted_set = set(deleted)

    # 2) 处理新增/修改：创建 blob
    import base64
    for path in added_modified:
        if path in deleted_set:
            continue
        # 用 git cat-file 读取 blob 原始字节（二进制安全，且不受中文路径影响）
        content = subprocess.run(
            ["git", "cat-file", "blob", f"{local_head}:{path}"],
            cwd=ROOT, capture_output=True).stdout
        if not content:
            # 兜底：直接读工作区文件
            fp = ROOT / path
            if fp.exists():
                content = fp.read_bytes()
        if not content:
            print(f"  ⚠️ 无法读取 {path}，跳过")
            continue
        r = requests.post(
            f"{API}/repos/{REPO}/git/blobs",
            headers={**H, "Content-Type": "application/json"},
            json={"content": base64.b64encode(content).decode("ascii"),
                  "encoding": "base64"})
        blob_sha = api_json(r)["sha"]
        tree_items.append({"path": path.replace("\\", "/"),
                           "mode": "100644", "type": "blob", "sha": blob_sha})
        print(f"  blob {path} -> {blob_sha[:8]} ({len(content)} 字节)")

    # 3) 保留未变动的文件 + 未被删除的文件
    changed_paths = set(added_modified)
    for path, e in existing.items():
        if path in changed_paths or path in deleted_set:
            continue
        tree_items.append({"path": path, "mode": e["mode"],
                           "type": "blob", "sha": e["sha"]})

    # 创建新 tree
    r = requests.post(
        f"{API}/repos/{REPO}/git/trees",
        headers={**H, "Content-Type": "application/json"},
        json={"base_tree": parent_tree_sha, "tree": tree_items})
    new_tree_sha = api_json(r)["sha"]
    print(f"新 tree: {new_tree_sha}")

    # 创建 commit
    r = requests.post(
        f"{API}/repos/{REPO}/git/commits",
        headers={**H, "Content-Type": "application/json"},
        json={"message": msg, "tree": new_tree_sha, "parents": [parent]})
    new_commit_sha = api_json(r)["sha"]
    print(f"新 commit: {new_commit_sha}")

    # 更新 main ref
    r = requests.patch(
        f"{API}/repos/{REPO}/git/refs/heads/main",
        headers={**H, "Content-Type": "application/json"},
        json={"sha": new_commit_sha, "force": False})
    api_json(r)
    print(f"✅ main 已更新到 {new_commit_sha}")

    # 同步本地：让本地 origin/main 指向新 commit（可选）
    print("\n🎉 推送完成")


if __name__ == "__main__":
    main()
