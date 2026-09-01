# -*- coding: utf-8 -*-
"""用 PyInstaller 打包成单 exe（onedir 模式，浏览器外置）
设计文档: docs/ARCHITECTURE.md 板块十四（打包与分发）
职责: 生成 dist/Auto Bank-Confirmation/。分发还需手动补模板/ico/说明/外置浏览器，
     详见 ARCHITECTURE.md 十七节"分发部署"标准动作。
"""
import os
import PyInstaller.__main__

root = os.path.dirname(os.path.abspath(__file__))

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
    '--name', 'Auto Bank-Confirmation',
    '--icon', os.path.join(root, 'AutoBankConfirmation.ico'),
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