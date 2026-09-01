# -*- coding: utf-8 -*-
from openpyxl import load_workbook
from core import excel_io


def test_read_dispatch_list(tmp_path):
    p = tmp_path / "list.xlsx"
    excel_io.write_template(p, ["函证编号", "项目名称", "银行名称", "银行账号"])
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active
    ws.append(["函证编号", "项目名称", "银行名称", "银行账号"])
    ws.append(["0001", "A项目", "工商银行", "123"])
    ws.append(["0002", "B项目", "建设银行", "456"])
    wb.save(p)
    rows = excel_io.read_rows(p)
    assert len(rows) == 2
    assert rows[0]["函证编号"] == "0001"
    assert rows[1]["银行账号"] == "456"


def test_write_result(tmp_path):
    p = tmp_path / "result.xlsx"
    headers = ["函证编号", "状态", "失败原因"]
    excel_io.write_result(p, headers, [
        {"函证编号": "0001", "状态": "成功", "失败原因": ""},
        {"函证编号": "0002", "状态": "失败", "失败原因": "超时"},
    ])
    wb = load_workbook(p)
    ws = wb.active
    assert ws.cell(2, 1).value == "0001"
    assert ws.cell(3, 3).value == "超时"


def test_read_rows_missing_file(tmp_path):
    rows = excel_io.read_rows(tmp_path / "none.xlsx")
    assert rows == []