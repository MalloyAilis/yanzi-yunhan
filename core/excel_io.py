# -*- coding: utf-8 -*-
"""Excel 读写：发函清单模板、清单读取、结果表写入
设计文档: docs/ARCHITECTURE.md 板块五（Excel 读写与模板）
职责: 三套模板(发函清单/批量制函/公司清单)生成 + 清单读取 + 结果写入。
     表头常量是 dispatcher 读取字段的唯一事实来源——改模板必须同步 dispatcher。
"""
from pathlib import Path
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment

# 批量发函清单的标准表头（与 dispatcher 读取字段一致）
DISPATCH_HEADERS = [
    "项目名称", "被审计企业", "银行账号", "银行名称", "银行联行号",
    "开户行名称", "银行所在省", "银行所在市", "银行详细地址", "内部备注",
    "询证开始日期", "询证结束日期", "函证模板",
]

# 批量制函清单的标准表头（与 dispatcher.batch_make 读取字段一致）
BATCH_MAKE_HEADERS = [
    "项目名称", "被审计企业", "银行账号", "银行名称", "银行联行号",
    "开户行名称", "银行所在省", "银行所在市", "银行详细地址", "内部备注",
    "询证基准日",
]

# 批量制函参数（公共区，每批次一次）
BATCH_MAKE_PARAMS = [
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

# 字段说明（写入模板说明页）
DISPATCH_FIELD_NOTES = {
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
    "询证开始日期": "【必填】询证日期区间，格式 yyyy-mm-dd，如 2025-01-01",
    "询证结束日期": "【必填】询证日期区间，格式 yyyy-mm-dd，如 2025-12-31",
    "函证模板": "【选填】格式一/格式二/验资业务，留空默认格式二",
}

EXAMPLE_ROW = {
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
    "询证开始日期": "2025-01-01",
    "询证结束日期": "2025-12-31",
    "函证模板": "格式二",
}


def write_template(path, headers):
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    wb.save(path)


def write_dispatch_template(path, with_example=True):
    """生成批量发函清单模板（含表头样式 + 示例行 + 填写说明页）"""
    wb = Workbook()
    ws = wb.active
    ws.title = "发函清单"
    # 表头
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="4472C4")
    ws.append(DISPATCH_HEADERS)
    for c in ws[1]:
        c.font = head_font
        c.fill = head_fill
        c.alignment = Alignment(horizontal="center", vertical="center")
    # 示例行
    if with_example:
        ws.append([EXAMPLE_ROW[h] for h in DISPATCH_HEADERS])
    # 列宽
    for i, h in enumerate(DISPATCH_HEADERS, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = max(18, len(h) * 2 + 6)
    ws.freeze_panes = "A2"
    # 说明页
    ns = wb.create_sheet("填写说明")
    ns.append(["字段", "说明"])
    for h in DISPATCH_HEADERS:
        ns.append([h, DISPATCH_FIELD_NOTES.get(h, "")])
    ns.column_dimensions["A"].width = 20
    ns.column_dimensions["B"].width = 90
    wb.save(path)


def read_rows(path, sheet_name="发函清单") -> list:
    """读取清单，首行为表头，返回 list[dict]
    sheet_name: 默认读取「发函清单」sheet（避免 wb.active 因用户最后激活的
    其他 sheet 而读错；找不到时回退第一个 sheet）"""
    p = Path(path)
    if not p.exists():
        return []
    wb = load_workbook(p, read_only=True, data_only=True)
    ws = wb[sheet_name] if sheet_name in wb.sheetnames else wb.worksheets[0]
    it = ws.iter_rows(values_only=True)
    try:
        headers = [str(h).strip() for h in next(it) if h is not None]
    except StopIteration:
        return []
    rows = []
    for r in it:
        if r is None or all(v is None or str(v).strip() == "" for v in r):
            continue
        d = {}
        for i, h in enumerate(headers):
            d[h] = r[i] if i < len(r) and r[i] is not None else ""
        rows.append(d)
    wb.close()
    return rows


def write_batch_make_template(path, with_example=True):
    """生成批量制函模板（独立于逐条制函模板）:
    发函清单(BATCH_MAKE_HEADERS) + 批量制函参数(BATCH_MAKE_PARAMS) + 填写说明"""
    wb = Workbook()
    ws = wb.active
    ws.title = "发函清单"
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="4472C4")
    ws.append(BATCH_MAKE_HEADERS)
    for c in ws[1]:
        c.font = head_font
        c.fill = head_fill
        c.alignment = Alignment(horizontal="center", vertical="center")
    if with_example:
        ex = {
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
        ws.append([ex[h] for h in BATCH_MAKE_HEADERS])
    for i, h in enumerate(BATCH_MAKE_HEADERS, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = max(18, len(h) * 2 + 6)
    ws.freeze_panes = "A2"
    # 批量制函参数 sheet
    ps = wb.create_sheet("批量制函参数")
    ps.append(["字段", "填写值"])
    for k, v in BATCH_MAKE_PARAMS:
        ps.append([k, v])
    ps.cell(row=ps.max_row + 2, column=1, value="说明: 批量制函时填充到公共信息区（每批次一次）")
    ps.column_dimensions["A"].width = 30
    ps.column_dimensions["B"].width = 40
    # 填写说明 sheet
    ns = wb.create_sheet("填写说明")
    ns.append(["字段", "说明"])
    for h in BATCH_MAKE_HEADERS:
        ns.append([h, DISPATCH_FIELD_NOTES.get(h, "")])
    ns.append(["", ""])
    ns.append(["批量制函参数", "回函地址/联系人/电话/邮箱/传真/邮编 + 事务所经办人姓名/职务/电话"])
    ns.append(["", "批量制函点「保存」仅保存为待提交草稿，不会提交（实测确认）"])
    ns.column_dimensions["A"].width = 20
    ns.column_dimensions["B"].width = 90
    wb.save(path)


def read_common_params(path) -> dict:
    """读取「批量制函参数」sheet 的公共信息（回函信息 + 经办人信息）
    返回 {字段: 值}，缺 sheet 时返回空 dict"""
    p = Path(path)
    if not p.exists():
        return {}
    try:
        wb = load_workbook(p, read_only=True, data_only=True)
        if "批量制函参数" not in wb.sheetnames:
            wb.close()
            return {}
        ws = wb["批量制函参数"]
        params = {}
        for r in ws.iter_rows(values_only=True):
            if r and r[0]:
                k = str(r[0]).strip()
                if k and k != "字段" and "说明" not in k:
                    params[k] = r[1] if len(r) > 1 and r[1] is not None else ""
        wb.close()
        return params
    except Exception:
        return {}


def read_company_list(path) -> list:
    """读取「公司清单」sheet（批量下载用），返回公司名称 list[str]
    列名为「公司名称」（兼容首行任意表头，取第一列文本）"""
    p = Path(path)
    if not p.exists():
        return []
    try:
        wb = load_workbook(p, read_only=True, data_only=True)
        ws = wb["公司清单"] if "公司清单" in wb.sheetnames else wb.worksheets[0]
        names = []
        for i, r in enumerate(ws.iter_rows(values_only=True)):
            if i == 0:
                continue  # 表头
            if r and r[0] is not None:
                v = str(r[0]).strip()
                if v and "说明" not in v:
                    names.append(v)
        wb.close()
        return names
    except Exception:
        return []


def write_company_template(path, with_example=True):
    """生成公司清单模板（批量下载用）"""
    wb = Workbook()
    ws = wb.active
    ws.title = "公司清单"
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="4472C4")
    ws.append(["公司名称"])
    for c in ws[1]:
        c.font = head_font
        c.fill = head_fill
    if with_example:
        ws.append(["示例企业有限公司"])
    ws.column_dimensions["A"].width = 50
    ns = wb.create_sheet("填写说明")
    ns.append(["字段", "说明"])
    ns.append(["公司名称", "【必填】每行一个公司名称，与平台被审计企业名称一致（批量下载按公司逐个筛选下载）"])
    wb.save(path)


def write_result(path, headers, rows):
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for row in rows:
        ws.append([row.get(h, "") for h in headers])
    wb.save(path)


def mark_failed_rows(path, failed_values, sheet_name="发函清单", header="银行账号",
                     color="FFFF0000"):
    """按「银行账号」把失败行标红（整行字体红色），非失败数据行清除红字。
    直接修改原文件；返回标红行数。failed_values 为需标红的银行账号集合。"""
    from copy import copy
    from openpyxl.styles import Color
    failed_values = {str(v).strip() for v in (failed_values or []) if str(v).strip()}
    p = Path(path)
    if not p.exists():
        return 0
    try:
        wb = load_workbook(p)
    except Exception:
        return 0
    try:
        ws = wb[sheet_name] if sheet_name in wb.sheetnames else wb.worksheets[0]
        col = None
        for c in range(1, ws.max_column + 1):
            if str(ws.cell(row=1, column=c).value or "").strip() == header:
                col = c
                break
        if col is None:
            return 0
        n = 0
        for r in range(2, ws.max_row + 1):
            val = str(ws.cell(row=r, column=col).value or "").strip()
            if not val:
                continue
            is_failed = val in failed_values
            for c in range(1, ws.max_column + 1):
                cc = ws.cell(row=r, column=c)
                f = copy(cc.font)
                f.color = Color(rgb=color) if is_failed else None
                cc.font = f
            if is_failed:
                n += 1
        try:
            wb.save(p)
        except Exception:
            return n  # 保存失败（如文件被占用）仍返回已处理行数
        return n
    finally:
        try:
            wb.close()
        except Exception:
            pass