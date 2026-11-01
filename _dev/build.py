# -*- coding: utf-8 -*-
"""用 PyInstaller 打包成单 exe（onedir 模式）
设计文档: docs/ARCHITECTURE.md 板块十四（打包与分发）
职责: 生成 dist/雁字云函/。运行时调用系统已安装的 Chrome/Edge，
     分发包不再外置浏览器；分发时补模板/ico/说明即可，
     详见 ARCHITECTURE.md 十七节"分发部署"标准动作。
"""
import os
import PyInstaller.__main__

# 本脚本位于 _dev/ 子目录，项目根目录是上一级
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 模板文件逐个收集（排除 Excel 打开时的 ~$ 临时锁文件，避免 PermissionError）
tpl_dir = os.path.join(root, 'templates')
add_data = []
for f in sorted(os.listdir(tpl_dir)):
    if f.startswith('~$'):
        continue
    add_data.append('--add-data')
    add_data.append(f'{os.path.join(tpl_dir, f)}{os.pathsep}templates')

PyInstaller.__main__.run([
    os.path.join(root, 'main.py'),
    '--onedir',              # 文件夹模式（exe + 依赖，浏览器外置）
    '--windowed',            # 无控制台窗口（GUI 程序）
    '--name', '雁字云函',
    '--icon', os.path.join(root, 'code.ico'),
    # 收集 playwright 完整包（含 node driver）
    '--collect-all', 'playwright',
    # 收集 customtkinter（含 assets 主题文件）
    '--collect-all', 'customtkinter',
    # 收集 openpyxl
    '--collect-all', 'openpyxl',
    # 模板文件（运行时读取，外置到 exe 同级；排除 ~$ 锁文件）
    *add_data,
    # 排除无依赖，减小体积
    '--exclude-module', 'pytest',
    '--exclude-module', 'numpy',
    '--exclude-module', 'pandas',
    '--exclude-module', 'matplotlib',
    '--exclude-module', 'scipy',
    '--exclude-module', 'PIL',
    '--exclude-module', 'lxml',
    '--exclude-module', 'sqlite3',
    '--clean',
    '--noconfirm',
])

# ---- 构建后自动补外置浏览器与说明（此前靠手动，容易遗漏）----
import shutil
from pathlib import Path

root_p = Path(root)
dist_app = root_p / 'dist' / '雁字云函'
if dist_app.exists():
    # 浏览器策略（2026-10-30 重写）：运行时优先调用系统已安装的 Chrome/Edge
    # （core/browser.py 自动探测 + 多级回退），分发包不再需要外置 browsers/ 目录，
    # 体积从 ~2GB 降到 ~100MB；目标机器只需装有 Chrome 或 Edge（Windows 自带 Edge）。
    md = root_p / 'docs' / '使用说明.md'
    if md.exists():
        (dist_app / '使用说明.txt').write_bytes(b'\xef\xbb\xbf' + md.read_bytes())
        print('[build] 使用说明.txt 已更新')