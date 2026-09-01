# -*- coding: utf-8 -*-
"""GUI 冒烟测试（工具面板风格 UI）: 6 功能可触发 / 模板下拉框 / 模板管理 / 登录可用"""
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

import customtkinter as ctk
from core import config, template_manager

# 必须先导入 gui.app：mock 的 resolve_name 不会自动导入子模块，
# 空 __init__.py 时 patch("gui.app.Worker") 会报 'module gui has no attribute app'
import gui.app  # noqa: F401

captured = []


class FakeWorker:
    def __init__(self, task, params, on_progress, on_done):
        captured.append((task, params))

    def start(self):
        pass


def test_smoke():
    config.ensure_dirs()
    ctk.set_appearance_mode('light')
    root = ctk.CTk()
    root.withdraw()
    with patch("gui.app.Worker", FakeWorker):
        from gui.app import App, FUNCTIONS
        app = App(root)

        # 1. 功能定义齐全（含常驻登录 + 分组 items）
        handlers = []
        for f in FUNCTIONS:
            if "items" in f:
                handlers.extend(i["handler"] for i in f["items"])
            elif "handler" in f:
                handlers.append(f["handler"])
        assert handlers == ["on_login", "on_dispatch", "on_batch_make",
                            "on_query", "on_batch_download", "on_scrape"], handlers
        print("[PASS] 功能定义齐全:", [f["nav"] for f in FUNCTIONS])

        # 2. handler 方法 + 模板下拉框存在
        for h in handlers:
            assert hasattr(app, h), f"缺少方法 {h}"
        assert hasattr(app, "template_menus")
        assert set(app.template_menus.keys()) == {"on_dispatch", "on_batch_make", "on_batch_download"}
        print("[PASS] 6 个 handler + 3 个模板下拉框存在")

        # 3. 已删除按编号下载相关
        assert not hasattr(app, "on_download"), "on_download 应已删除"
        assert not hasattr(app, "ids_text"), "ids_text 应已删除"
        print("[PASS] 按编号下载功能已移除")

        # 4. 登录常驻可用（会话状态控件 + 登录按钮指向 on_login）
        assert hasattr(app, "session_text")
        assert hasattr(app, "session_dot")
        assert hasattr(app, "login_btn")
        print("[PASS] 登录会话控件常驻，按钮命令:", app.login_btn.cget("command"))

        # 4b. 手动刷新按钮（顶栏 + 多账号）存在
        assert hasattr(app, "refresh_btn"), "顶栏缺少手动「刷新」按钮"
        assert app.refresh_btn.cget("command") == app._refresh_session
        print("[PASS] 顶栏手动刷新按钮存在，命令:", app.refresh_btn.cget("command"))

        # 5. 单按钮功能路由
        app.on_query()
        app.on_scrape()
        assert captured[-2:] == [("query", {}), ("scrape", {})], captured[-2:]
        print("[PASS] 查询/抓取路由正确:", captured[-2:])

        # 6. 模板管理：临时目录添加模板 → 下拉框选择 → 执行
        tmp = Path(tempfile.mkdtemp())
        orig_dir = template_manager.config.MANAGED_TEMPLATES_DIR
        template_manager.config.MANAGED_TEMPLATES_DIR = tmp
        try:
            src = tmp / "src.xlsx"
            src.write_bytes(b"fake")
            template_manager.add_template("测试发函模板", "dispatch", src)
            template_manager.add_template("测试批量模板", "batch_make", src)
            template_manager.add_template("测试公司模板", "batch_download", src)
            app._refresh_template_menus()

            app._on_template_selected("on_dispatch", "测试发函模板")
            assert app.selected["on_dispatch"] == "测试发函模板"
            assert app.run_buttons["on_dispatch"].cget("state") == "normal"
            app.on_dispatch()
            assert captured[-1] == ("dispatch", {"excel": str(tmp / "测试发函模板.xlsx")}), captured[-1]
            print("[PASS] 逐条制函 -> 下拉框选模板执行")

            app._on_template_selected("on_batch_make", "测试批量模板")
            app.on_batch_make()
            assert captured[-1] == ("batch_make", {"excel": str(tmp / "测试批量模板.xlsx")}), captured[-1]
            print("[PASS] 批量制函 -> 下拉框选模板执行")

            app._on_template_selected("on_batch_download", "测试公司模板")
            app.on_batch_download()
            assert captured[-1] == ("batch_download", {"excel": str(tmp / "测试公司模板.xlsx")}), captured[-1]
            print("[PASS] 批量下载 -> 下拉框选模板执行")

            # 7. 未选模板直接执行不启动 Worker
            app._on_template_selected("on_dispatch", "（无模板）")
            n = len(captured)
            app.on_dispatch()
            assert len(captured) == n
            print("[PASS] 未选模板时「开始执行」不启动 Worker")

            # 8. 模板管理 tab 控件齐全 + 开户行识别
            assert hasattr(app, "tm_list_frame")
            assert hasattr(app, "tm_bank_text")
            assert hasattr(app, "tm_preview")
            assert hasattr(app, "tm_write_menu")
            assert not hasattr(app, "tm_type_menu"), "类型下拉框应已移除（模板不分类）"
            app.tm_bank_text.insert("1.0", "中国工商银行股份有限公司贵阳云岩支行")
            app._tm_parse()
            assert len(app._tm_parsed_rows) == 1
            assert app._tm_parsed_rows[0]["银行名称"] == "中国工商银行股份有限公司"
            assert app._tm_parsed_rows[0]["开户行名称"] == "贵阳云岩支行"
            print("[PASS] 模板管理 tab 控件齐全（无类型下拉框）+ 开户行识别正确")
        finally:
            template_manager.config.MANAGED_TEMPLATES_DIR = orig_dir

        # 9. 日志区
        app._log("冒烟测试日志")
        app._clear_log()
        print("[PASS] 日志区正常")

    root.destroy()
    print("\n===== 新 UI 冒烟测试全部通过 =====")


if __name__ == "__main__":
    test_smoke()