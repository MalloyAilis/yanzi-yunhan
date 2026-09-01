# -*- coding: utf-8 -*-
"""修复 batch_test.py 第47行（完整替换）"""
from pathlib import Path

p = Path(r"C:\Users\Ailis\bpbc-tool\probe\batch_test.py")
lines = p.read_text(encoding="utf-8").splitlines()

for i, line in enumerate(lines):
    if "read_rows" in line:
        print(f"{i+1}: {line}")
        lines[i] = '    rows = excel_io.read_rows(BASE / "templates" / "发函清单模板.xlsx")'

p.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("完成")
