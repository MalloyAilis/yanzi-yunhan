# -*- coding: utf-8 -*-
"""修改 batch_test.py 数据源为模板"""
from pathlib import Path

p = Path(r"C:\Users\Ailis\bpbc-tool\probe\batch_test.py")
s = p.read_text(encoding="utf-8")

old_rows = 'rows = excel_io.read_rows(DATA / '
new_rows = 'rows = excel_io.read_rows(BASE / "templates" / "发函清单模板.xlsx")'
if old_rows in s:
    s = s.replace(old_rows, new_rows)
    print("rows 行已替换")
else:
    # 尝试完整块替换
    import re
    m = re.search(r'rows = excel_io\.read_rows\([^\n]+\)\n\s*result\["rows"\] = len\(rows\)\n\s*result\["src"\] = [^\n]+', s)
    if m:
        print("完整块:", repr(m.group(0)))
    else:
        print("rows 行未找到, 搜索 DATA 引用:")
        for i, line in enumerate(s.splitlines(), 1):
            if "excel_io" in line or "DATA" in line:
                print(f"  {i}: {line}")

p.write_text(s, encoding="utf-8")
print("保存完成")
