# -*- coding: utf-8 -*-
"""恢复发函清单模板为纯逐条制函模板: 去掉批量制函参数sheet + 询证基准日列"""
from pathlib import Path
from openpyxl import load_workbook

f = Path(r"C:\Users\Ailis\bpbc-tool\templates\发函清单模板.xlsx")
wb = load_workbook(f)

# 1. 删除批量制函参数 sheet
if "批量制函参数" in wb.sheetnames:
    del wb["批量制函参数"]
    print("已删除批量制函参数 sheet")

# 2. 发函清单 sheet: 删除询证基准日列(第14列)
ws = wb["发函清单"]
if ws.max_column >= 14:
    ws.delete_cols(14)
    print("已删除询证基准日列")

# 3. 填写说明 sheet: 删除询证基准日说明行
ws2 = wb["填写说明"]
for row in ws2.iter_rows(min_row=2):
    if row[0].value and str(row[0].value).strip() == "询证基准日":
        ws2.delete_rows(row[0].row)
        print("已删除填写说明中的询证基准日行")
        break

wb.save(f)
print("发函清单模板已恢复为纯逐条制函模板")