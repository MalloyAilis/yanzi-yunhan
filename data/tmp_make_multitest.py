# -*- coding: utf-8 -*-
"""构造多量制函测试数据: 基于两个模板复制, 填充 N 行唯一账号数据"""
from pathlib import Path
from openpyxl import load_workbook

BASE = Path(r"C:\Users\Ailis\bpbc-tool")
OUT_DIR = BASE / "data" / "multitest"
OUT_DIR.mkdir(exist_ok=True)

# 1. 发函清单模板 -> 逐条制函测试 (5 行)
src = BASE / "templates" / "发函清单模板.xlsx"
wb = load_workbook(src)
ws = wb["发函清单"]
# 保留表头(第1行), 清掉旧示例行, 填 5 行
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
    "内部备注": "多量测试",
    "询证开始日期": "2025-01-01",
    "询证结束日期": "2025-12-31",
    "函证模板": "格式二",
}
heads = [c.value for c in ws[1]]
for n in range(5):
    acct = f"12345678901234567890{n + 4}"  # 唯一账号 904-908
    row = dict(base, **{"银行账号": acct})
    ws.append([row.get(h, "") for h in heads])
wb.save(OUT_DIR / "发函清单模板_多量测试.xlsx")
print("逐条制函测试数据:", OUT_DIR / "发函清单模板_多量测试.xlsx", ws.max_row - 1, "行")

# 2. 批量制函模板 -> 批量制函测试 (5 行)
src2 = BASE / "templates" / "批量制函模板.xlsx"
wb2 = load_workbook(src2)
ws2 = wb2["发函清单"]
while ws2.max_row > 1:
    ws2.delete_rows(2)
base2 = {
    "项目名称": "示例项目2025年年审",
    "被审计企业": "示例企业有限公司",
    "银行名称": "中国邮政储蓄银行股份有限公司",
    "银行联行号": "",
    "开户行名称": "中国邮政储蓄银行股份有限公司北京分行",
    "银行所在省": "",
    "银行所在市": "",
    "银行详细地址": "示例地址",
    "内部备注": "多量测试",
    "询证基准日": "2025-12-31",
}
heads2 = [c.value for c in ws2[1]]
for n in range(5):
    acct = f"1234567890123456789{n + 9}"  # 唯一账号 9-13
    row = dict(base2, **{"银行账号": acct})
    ws2.append([row.get(h, "") for h in heads2])
# 确认批量制函参数 sheet 保留
assert "批量制函参数" in wb2.sheetnames
wb2.save(OUT_DIR / "批量制函模板_多量测试.xlsx")
print("批量制函测试数据:", OUT_DIR / "批量制函模板_多量测试.xlsx", ws2.max_row - 1, "行")
