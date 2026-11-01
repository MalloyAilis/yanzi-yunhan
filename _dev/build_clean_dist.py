# -*- coding: utf-8 -*-
"""从最新 PyInstaller 产物刷新「纯净版」分发包 + zip。可重复执行。

产物目录: dist/雁字云函/ (exe + _internal + 残留 .links)
纯净包:   dist/雁字云函_纯净版/  (无 .links、无运行数据、含发布件)
zip:      dist/雁字云函_纯净版_YYYYMMDD.zip (含顶层目录)

2026-10-30: 运行时改用系统已安装的 Chrome/Edge（core/browser.py 自动探测），
纯净包不再复制 browsers/ 目录（目标机只需装有 Chrome 或 Edge，Windows 自带 Edge）。

发布件来源就近取（不依赖 dist 里手放的副本）：
  - 使用说明.txt  ← docs/使用说明.md
  - 使用操作手册.pptx ← docs/使用操作手册.pptx
  - 银行联行号.xlsx  ← output/银行联行号.xlsx（若已抓取生成）
  缺失的发布件只告警、不阻断（核心交付是 exe 本体）。
"""
import shutil
import sys
import zipfile
from pathlib import Path
from datetime import date

ROOT = Path(__file__).resolve().parent.parent  # 项目根（本脚本位于 _dev/ 子目录，需上溯一级）
DIST = ROOT / "dist"
SRC = DIST / "雁字云函"
PKG = DIST / "雁字云函_纯净版"

# 应用版本号：优先从 core/config.py 读取，缺失则回退日期
try:
    import importlib.util
    spec = importlib.util.spec_from_file_location("_cfg", ROOT / "core" / "config.py")
    _cfg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(_cfg)
    APP_VERSION = getattr(_cfg, "APP_VERSION", None)
    APP_NAME = getattr(_cfg, "APP_NAME", "雁字云函")
except Exception:
    APP_VERSION = None
    APP_NAME = "雁字云函"

# 发布件：(目标包内文件名, 项目内源路径, 是否必需)。源路径相对 ROOT。
PUBLISHED = [
    ("使用操作手册.pptx", ROOT / "docs" / "使用操作手册.pptx", False),
    ("区块链函证银行信息.xlsx", ROOT / "output" / "银行信息.xlsx", False),
    ("银行联行号.xlsx", ROOT / "output" / "银行联行号.xlsx", False),
]


def main():
    if not SRC.exists():
        print("!! 产物目录不存在:", SRC)
        print("   请先运行 build.py 生成 dist/雁字云函/")
        sys.exit(1)
    if PKG.exists():
        shutil.rmtree(PKG)

    # 1) 全量拷贝 exe 产物
    shutil.copytree(SRC, PKG, ignore=shutil.ignore_patterns(".links"))
    # 1b) 剔除构建时可能带出的 browsers/（现用系统 Chrome/Edge，不需要外置浏览器）
    browsers = PKG / "browsers"
    if browsers.exists():
        shutil.rmtree(browsers)
        print("已剔除: browsers/（运行时用系统 Chrome/Edge）")
    # 2) 清空运行数据（保留空目录结构，避免泄露上一台的登录会话）
    for sub in ["data/logs", "data/sessions", "output"]:
        d = PKG / sub
        d.mkdir(parents=True, exist_ok=True)
        for f in d.iterdir():
            if f.is_file() or f.is_symlink():
                f.unlink()
            elif f.is_dir():
                shutil.rmtree(f)
    # 3) 使用说明.txt（由 docs/使用说明.md 生成，UTF-8 BOM）
    src_md = ROOT / "docs" / "使用说明.md"
    txt = PKG / "使用说明.txt"
    if src_md.exists():
        txt.write_bytes(b"\xef\xbb\xbf" + src_md.read_bytes())
        print("[发布] 使用说明.txt")
    else:
        print("!! 缺使用说明.md:", src_md)
    # 4) 发布件（从项目内就近取；缺失告警不阻断）
    missing_published = []
    for name, src, required in PUBLISHED:
        if src.exists():
            shutil.copy2(src, PKG / name)
            print(f"[发布] {name}")
        else:
            missing_published.append(name)
            print(f"!! 缺发布件(跳过): {name}  <- {src}")
    # 5) zip（含顶层目录；文件名带版本号，便于 GitHub Releases 分发）
    today = date.today().strftime("%Y%m%d")
    if APP_VERSION:
        zname = f"{APP_NAME}_v{APP_VERSION}.zip"
    else:
        zname = f"{APP_NAME}_纯净版_{today}.zip"
    zpath = DIST / zname
    if zpath.exists():
        zpath.unlink()
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in sorted(PKG.rglob("*")):
            arc = PKG.name + "/" + p.relative_to(PKG).as_posix()
            zf.write(p, arc)
    # 6) 校验
    n_files = sum(1 for p in PKG.rglob("*") if p.is_file())
    size_mb = sum(p.stat().st_size for p in PKG.rglob("*") if p.is_file()) / 1048576
    n_entries, n_dirs = 0, 0
    with zipfile.ZipFile(zpath) as zf:
        for info in zf.infolist():
            if info.is_dir():
                n_dirs += 1
            else:
                n_entries += 1
    print(f"包: {n_files} 文件 / {size_mb:.2f} MB")
    print(f"zip: {n_entries} 文件条目 + {n_dirs} 目录条目 / {zpath.stat().st_size / 1048576:.2f} MB")
    checks = {
        ".links 剔除": not any(PKG.rglob(".links")),
        "data 空": not any((PKG / "data").rglob("*.*")) if (PKG / "data").exists() else False,
        "exe 在": (PKG / "雁字云函.exe").exists(),
        "无内置浏览器(用系统Chrome/Edge)": not (PKG / "browsers").exists(),
        "说明在": (PKG / "使用说明.txt").exists(),
    }
    for k, v in checks.items():
        print(f"  {'OK' if v else '**FAIL**'} {k}")
    if not all(checks.values()):
        sys.exit(2)
    if missing_published:
        print(f"  [提示] 以下发布件未找到，已跳过（不影响 exe 本体）: {', '.join(missing_published)}")


if __name__ == "__main__":
    main()
