# -*- coding: utf-8 -*-
"""生成独立批量制函模板: 发函清单(批量制函字段) + 批量制函参数 + 填写说明"""
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

BASE = Path(r"C:\Users\Ailis\bpbc-tool")
OUT = BASE / "templates" / "批量制函模板.xlsx"

# 批量制函清单字段（与 dispatcher.batch_make 读取一致）
BM_HEADERS = [
    "项目名称", "被审计企业", "银行账号", "银行名称", "银行联行号",
    "开户行名称", "银行所在省", "银行所在市", "银行详细地址", "内部备注",
    "询证基准日",
]

BM_NOTES = {
    "项目名称": "【必填】必须是平台已有项目的完整名称（项目管理页查看）",
    "被审计企业": "【必填】必须是平台企业库中的企业名称（可在选择弹窗中搜索到）",
    "银行账号": "【必填】每行必须唯一，平台不允许重复参数的函证",
    "银行名称": "【必填】平台支持的银行名称（银行信息页可查），如：中国邮政储蓄银行股份有限公司",
    "银行联行号": "【选填】一般选银行后自动生成；如需指定可填写覆盖",
    "开户行名称": "【必填】开户行全称，如：中国邮政储蓄银行股份有限公司北京分行",
    "银行所在省": "【选填】一般选银行后自动带出；如需指定需从下拉选择",
    "银行所在市": "【选填】一般选银行后自动带出；如需指定需从下拉选择",
    "银行详细地址": "【必填】银行所在详细地址",
    "内部备注": "【选填】内部备注，可留空",
    "询证基准日": "【必填】询证基准日，格式 yyyy-mm-dd，如 2025-12-31",
}

# 批量制函参数（公共区，每批次一次）
BM_PARAMS = [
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

EXAMPLE = {
    "项目名称": "示例项目2025年年审",
    "被审计企业": "示例企业有限公司",
    "银行账号": "123456789012345678901",
    "银行名称": "中国邮政储蓄银行股份有限公司",
    "银行联行号": "",
    "开户行名称": "中国邮政储蓄银行股份有限公司北京分行",
    "银行所在省": "",
    "银行所在市": "",
    "银行详细地址": "示例地址",
    "内部备注": "示例行，可删除",
    "询证基准日": "2025-12-31",
}


def main():
    wb = Workbook()
    ws = wb.active
    ws.title = "发函清单"
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="4472C4")
    ws.append(BM_HEADERS)
    for c in ws[1]:
        c.font = head_font
        c.fill = head_fill
        c.alignment = Alignment(horizontal="center", vertical="center")
    ws.append([EXAMPLE[h] for h in BM_HEADERS])
    for i, h in enumerate(BM_HEADERS, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = max(18, len(h) * 2 + 6)
    ws.freeze_panes = "A2"

    # 批量制函参数 sheet
    ps = wb.create_sheet("批量制函参数")
    ps.append(["字段", "填写值"])
    for k, v in BM_PARAMS:
        ps.append([k, v])
    ps.cell(row=ps.max_row + 2, column=1, value="说明: 批量制函时填充到公共信息区（每批次一次）")
    ps.column_dimensions["A"].width = 30
    ps.column_dimensions["B"].width = 40

    # 填写说明 sheet
    ns = wb.create_sheet("填写说明")
    ns.append(["字段", "说明"])
    for h in BM_HEADERS:
        ns.append([h, BM_NOTES.get(h, "")])
    ns.append(["", ""])
    ns.append(["批量制函参数", "回函地址/联系人/电话/邮箱/传真/邮编 + 事务所经办人姓名/职务/电话"])
    ns.append(["", "批量制函点「保存」仅保存为待提交草稿，不会提交（实测确认）"])
    ns.column_dimensions["A"].width = 20
    ns.column_dimensions["B"].width = 90

    wb.save(OUT)
    print("已生成:", OUT)


if __name__ == "__main__":
    main()