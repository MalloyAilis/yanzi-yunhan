# -*- coding: utf-8 -*-
"""修复 batch_test.py: 完整替换 src 行"""
from pathlib import Path

p = Path(r"C:\Users\Ailis\bpbc-tool\probe\batch_test.py")
lines = p.read_text(encoding="utf-8").splitlines()

for i, line in enumerate(lines):
    if 'result["src"]' in line:
        print(f"旧行 {i+1}: {line}")
        lines[i] = '    result["src"] = str(BASE / "templates" / "发函清单模板.xlsx")'

p.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("完成")