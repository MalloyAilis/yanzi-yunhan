# -*- coding: utf-8 -*-
"""模板管理测试：开户行全称识别 + 模板注册表 + 写入"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import template_manager as tm


class TestParseBankFullname:
    def test_国有大行_股份有限公司后缀(self):
        r = tm.parse_bank_fullname("中国工商银行股份有限公司贵阳云岩支行")
        assert r["银行名称"] == "中国工商银行股份有限公司"
        assert r["开户行名称"] == "贵阳云岩支行"

    def test_邮政储蓄(self):
        r = tm.parse_bank_fullname("中国邮政储蓄银行股份有限公司贵阳市分行")
        assert r["银行名称"] == "中国邮政储蓄银行股份有限公司"
        assert r["开户行名称"] == "贵阳市分行"

    def test_城商行_无后缀(self):
        r = tm.parse_bank_fullname("贵阳银行云岩支行")
        assert r["银行名称"] == "贵阳银行"
        assert r["开户行名称"] == "云岩支行"

    def test_城商行_股份有限公司(self):
        r = tm.parse_bank_fullname("贵阳银行股份有限公司观山湖支行")
        assert r["银行名称"] == "贵阳银行股份有限公司"
        assert r["开户行名称"] == "观山湖支行"

    def test_农商行(self):
        r = tm.parse_bank_fullname("贵州花溪农村商业银行股份有限公司青岩支行")
        assert r["银行名称"] == "贵州花溪农村商业银行股份有限公司"
        assert r["开户行名称"] == "青岩支行"

    def test_村镇银行(self):
        r = tm.parse_bank_fullname("贵阳乌当富民村镇银行股份有限公司新天支行")
        assert r["银行名称"] == "贵阳乌当富民村镇银行股份有限公司"
        assert r["开户行名称"] == "新天支行"

    def test_空值(self):
        r = tm.parse_bank_fullname("")
        assert r["银行名称"] == "" and r["开户行名称"] == ""

    def test_无法识别_全称放银行名称(self):
        r = tm.parse_bank_fullname("某非标准机构名称")
        assert r["银行名称"] == "某非标准机构名称"
        assert r["开户行名称"] == ""


class TestParseBankLines:
    def test_多行(self):
        rows = tm.parse_bank_lines(
            "中国工商银行股份有限公司贵阳云岩支行\n"
            "交通银行股份有限公司贵阳林城西路支行\n\n"
            "贵阳银行云岩支行")
        assert len(rows) == 3
        assert rows[0]["银行名称"] == "中国工商银行股份有限公司"
        assert rows[1]["银行名称"] == "交通银行股份有限公司"
        assert rows[2]["银行名称"] == "贵阳银行"


class TestTemplateRegistry:
    def test_add_list_remove(self, tmp_path, monkeypatch):
        # 用临时目录模拟模板管理目录；源文件放子目录避免被 list_templates 扫描
        monkeypatch.setattr(tm.config, "MANAGED_TEMPLATES_DIR", tmp_path)
        src_dir = tmp_path / "src_dir"
        src_dir.mkdir()
        src = src_dir / "src.xlsx"
        src.write_bytes(b"fake-excel")
        tm.add_template("测试模板", "batch_make", src)
        lst = tm.list_templates("batch_make")
        assert any(t["name"] == "测试模板" for t in lst)
        assert tm.get_path("测试模板") is not None
        assert tm.remove_template("测试模板") is True
        assert all(t["name"] != "测试模板" for t in tm.list_templates())

    def test_add_duplicate(self, tmp_path, monkeypatch):
        monkeypatch.setattr(tm.config, "MANAGED_TEMPLATES_DIR", tmp_path)
        src_dir = tmp_path / "src_dir"
        src_dir.mkdir()
        src = src_dir / "src.xlsx"
        src.write_bytes(b"fake-excel")
        tm.add_template("A", "dispatch", src)
        with pytest.raises(FileExistsError):
            tm.add_template("A", "dispatch", src)  # 同名不自动重命名，抛异常

    def test_unknown_type(self, tmp_path, monkeypatch):
        monkeypatch.setattr(tm.config, "MANAGED_TEMPLATES_DIR", tmp_path)
        src_dir = tmp_path / "src_dir"
        src_dir.mkdir()
        src = src_dir / "src.xlsx"
        src.write_bytes(b"fake-excel")
        with pytest.raises(ValueError):
            tm.add_template("A", "bad_type", src)


class TestDetectTemplateType:
    def _make(self, tmp_path, headers):
        from openpyxl import Workbook
        p = tmp_path / "t.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.append(headers)
        wb.save(p)
        return p

    def test_batch_make(self, tmp_path):
        p = self._make(tmp_path, ["项目名称", "银行名称", "询证基准日"])
        assert tm.detect_template_type(p) == "batch_make"

    def test_dispatch(self, tmp_path):
        p = self._make(tmp_path, ["项目名称", "询证开始日期", "询证结束日期"])
        assert tm.detect_template_type(p) == "dispatch"

    def test_company_list(self, tmp_path):
        p = self._make(tmp_path, ["公司名称"])
        assert tm.detect_template_type(p) == "batch_download"

    def test_default(self, tmp_path):
        p = self._make(tmp_path, ["随便", "列"])
        assert tm.detect_template_type(p) == "dispatch"