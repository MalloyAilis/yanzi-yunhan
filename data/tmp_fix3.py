# -*- coding: utf-8 -*-
"""修复 batch_test.py: src 路径 + goto 超时"""
from pathlib import Path

p = Path(r"C:\Users\Ailis\bpbc-tool\probe\batch_test.py")
s = p.read_text(encoding="utf-8")

# 1. 修复 src 行
old_src = 'result["src"] = str(DATA / '
new_src = 'result["src"] = str(BASE / "templates" / "发函清单模板.xlsx")'
if old_src in s:
    s = s.replace(old_src, new_src)
    print("src 行已替换")
else:
    print("src 行未找到")

# 2. 增加 goto 超时: page.goto(SITE + "#/login", wait_until="domcontentloaded")
old_goto = 'page.goto(SITE + "#/login", wait_until="domcontentloaded")'
new_goto = 'page.goto(SITE + "#/login", wait_until="domcontentloaded", timeout=60000)'
if old_goto in s:
    s = s.replace(old_goto, new_goto)
    print("goto 超时已增加")
else:
    print("goto 行未找到")

p.write_text(s, encoding="utf-8")
print("保存完成")