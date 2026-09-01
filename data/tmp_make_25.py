# -*- coding: utf-8 -*-
"""构造 25 行批量制函测试数据(验证自动分批: 20+5)"""
from pathlib import Path
from openpyxl import load_workbook

BASE = Path(r"C:\Users\Ailis\bpbc-tool")
OUT_DIR = BASE / "data" / "multitest"
OUT_DIR.mkdir(exist_ok=True)

src = BASE / "templates" / "批量制函模板.xlsx"
wb = load_workbook(src)
ws = wb["发函清单"]
while ws.max_row > 1:
    ws.delete_rows(2)
base = {
    "项目名称": "示例项目2025年年审",
    "被审计企业": "示例企业有限公司",
    "银行名称": "中国邮政储蓄银行股份有限公司",
    "银行联行号": "",
    "开户行名称": "中国邮政储蓄银行股份有限公司北京分行",
    "银行所在省": "",
    "银行所在市": "",
    "银行详细地址": "示例地址",
    "内部备注": "分批测试",
    "询证基准日": "2025-12-31",
}
heads = [c.value for c in ws[1]]
for n in range(25):
    acct = f"1234567890123456789{n + 20}"  # 唯一账号 20-44
    row = dict(base, **{"银行账号": acct})
    ws.append([row.get(h, "") for h in heads])
assert "批量制函参数" in wb.sheetnames
wb.save(OUT_DIR / "批量制函模板_25行.xlsx")
print("批量制函 25 行测试数据:", OUT_DIR / "批量制函模板_25行.xlsx")