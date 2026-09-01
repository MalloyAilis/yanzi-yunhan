# -*- coding: utf-8 -*-
"""更新发函清单模板: 增加询证基准日列 + 批量制函参数sheet"""
from pathlib import Path
from openpyxl import load_workbook

f = Path(r"C:\Users\Ailis\bpbc-tool\templates\发函清单模板.xlsx")
wb = load_workbook(f)

# 1. 发函清单 sheet: 增加询证基准日列
ws = wb["发函清单"]
if ws.max_column == 13:
    # 表头: 第14列询证基准日
    ws.cell(row=1, column=14, value="询证基准日")
    # 填写说明: 第14列说明
    ws2 = wb["填写说明"]
    ws2.cell(row=ws2.max_row + 1, column=1, value="询证基准日")
    ws2.cell(row=ws2.max_row, column=2, value="选填】格式 yyyy-mm-dd，如 2025-12-31（批量制函用）")
    print("发函清单已增加询证基准日列")
else:
    print(f"发函清单列数={ws.max_column}, 未修改")

# 2. 新增 批量制函参数 sheet
if "批量制函参数" not in wb.sheetnames:
    ws3 = wb.create_sheet("批量制函参数")
    headers = ["字段", "填写值"]
    params = [
        ("回函地址", ""),
        ("回函联系人", ""),
        ("回函电话", ""),
        ("回函电子邮箱", ""),
        ("回函传真", ""),
        ("回函邮编", ""),
        ("会计师事务所经办人姓名", ""),
        ("会计师事务所经办人职务", ""),
        ("会计师事务所经办人电话", ""),
    ]
    ws3.append(headers)
    for k, v in params:
        ws3.append([k, v])
    # 说明
    ws3.cell(row=ws3.max_row + 2, column=1, value="说明: 批量制函时填充到公共信息区（每批次一次）")
    print("批量制函参数 sheet 已创建")
else:
    print("批量制函参数 sheet 已存在")

wb.save(f)
print("模板已保存:", f)
