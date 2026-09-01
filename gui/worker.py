# -*- coding: utf-8 -*-
"""后台任务线程（任务分发 + 会话校验）
设计文档: docs/ARCHITECTURE.md 板块十三（后台任务线程）
职责: Worker(threading.Thread) 后台执行任务避免阻塞 GUI。
     新增功能流程: app.py FUNCTIONS 注册 → App.on_* → 本文件加 elif 分支。
     线程约定: run() 内只经 on_progress/on_done 回调(它们转主线程 ui_queue),
     绝不直接改控件。
"""
import threading
from core import accounts, browser, dispatcher, query, downloader, scraper, excel_io


def _check_session(session_file=None):
    """任务启动前检查会话有效性；无效则抛错提示重新登录。
    session_file: 账号独立会话文件路径；None 时检查默认 session.json。"""
    st = browser.session_status(session_file)
    if st["status"] == "missing":
        raise RuntimeError("未检测到登录会话，请先在界面右上角点「登录」并完成登录")
    if st["status"] == "expired":
        remain = st.get("remain_min")
        raise RuntimeError(f"登录会话已过期({remain:.0f}分钟前失效)，"
                           f"请先在界面右上角点「登录」重新登录（登录后请在 5 分钟内执行任务）")


class Worker(threading.Thread):
    def __init__(self, task: str, params: dict, on_progress, on_done,
                 account: str | None = None, stop_event=None):
        super().__init__(daemon=True)
        self.task = task
        self.params = params
        self.on_progress = on_progress
        self.on_done = on_done
        self.account = account
        self.stop_event = stop_event

    def _session_file(self):
        """account 指定时返回其独立会话文件，否则 None（用默认 session.json）"""
        if self.account is None:
            return None
        return accounts.account_session_file(self.account)

    def _open_browser(self):
        """多账号用账号独立会话打开浏览器；单账号保持原默认行为"""
        session_file = self._session_file()
        if session_file is not None:
            return browser.open_browser(storage_state=str(session_file))
        return browser.open_browser()

    def run(self):
        try:
            result = None
            session_file = self._session_file()
            if self.task == "dispatch":
                rows = excel_io.read_rows(self.params["excel"])
                if not rows or "询证开始日期" not in rows[0] or "询证结束日期" not in rows[0]:
                    raise RuntimeError("清单缺少「询证开始日期/询证结束日期」列，"
                                       "请使用发函清单模板（templates/发函清单模板.xlsx）"
                                       "（函证制作/逐条制函路径）")
                _check_session(session_file)
                with self._open_browser() as (page, ctx):
                    result = dispatcher.dispatch_batch(page, rows, progress=self.on_progress)
            elif self.task == "batch_make":
                rows = excel_io.read_rows(self.params["excel"])
                if not rows or "询证基准日" not in rows[0]:
                    raise RuntimeError("清单缺少「询证基准日」列，"
                                       "请使用批量制函模板（templates/批量制函模板.xlsx）"
                                       "（批量制函路径）")
                common = excel_io.read_common_params(self.params["excel"])
                if not common:
                    raise RuntimeError("未读取到「批量制函参数」sheet（回函信息/经办人信息），"
                                       "请使用批量制函模板（templates/批量制函模板.xlsx）")
                _check_session(session_file)
                with self._open_browser() as (page, ctx):
                    result = dispatcher.batch_make(page, rows, common=common, progress=self.on_progress)
            elif self.task == "query":
                _check_session(session_file)
                with self._open_browser() as (page, ctx):
                    result = query.query_to_excel(page)
            elif self.task == "batch_download":
                companies = excel_io.read_company_list(self.params["excel"])
                if not companies:
                    raise RuntimeError("未读取到公司清单，"
                                       "请使用公司清单模板（templates/公司清单模板.xlsx）")
                _check_session(session_file)
                with self._open_browser() as (page, ctx):
                    result = downloader.batch_download_by_company(page, companies, progress=self.on_progress)
            elif self.task == "scrape":
                _check_session(session_file)
                with self._open_browser() as (page, ctx):
                    result = scraper.scrape_bank_info(page)
            self.on_done(True, result)
        except Exception as e:
            self.on_done(False, f"{type(e).__name__}: {e}")