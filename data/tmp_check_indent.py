# -*- coding: utf-8 -*-
import re
src = open(r"C:\Users\Ailis\bpbc-tool\gui\app.py", encoding="utf-8").read()
m = re.search(r'with browser\.open_browser[^\n]*\n(.*?)self\._log\("请在浏览器中登录"\)', src, re.S)
if m:
    print("请在浏览器中登录 之前的缩进内容:", repr(m.group(1)))
    indented = m.group(1).startswith("                    ")  # 应在 with 块内
    print("是否在 with 块内(20空格缩进):", indented)
else:
    print("未匹配")
