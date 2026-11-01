# -*- coding: utf-8 -*-
"""后台任务线程（任务分发 + 会话校验）
设计文档: docs/ARCHITECTURE.md 板块十三（后台任务线程）
职责: Worker(threading.Thread) 后台执行任务避免阻塞 GUI。
     新增功能流程: app.py FUNCTIONS 注册 → App.on_* → 本文件加 elif 分支。
     线程约定: run() 内只经 on_progress/on_done 回调(它们转主线程 ui_queue),
     绝不直接改控件。
"""
import threading
from core import (accounts, browser, dispatcher, query, downloader, scraper,
                  excel_io, api, status_manager)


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
    if st["status"] == "invalid":
        raise RuntimeError("会话文件异常或已损坏，请先在界面右上角点「登录」重新登录")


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
        """多账号用账号独立会话打开浏览器；单账号保持原默认行为。
        浏览器解析/回退过程打到任务日志（on_progress 线程安全）。"""
        session_file = self._session_file()
        log = lambda m: self.on_progress(0, 0, m)
        if session_file is not None:
            return browser.open_browser(storage_state=str(session_file), log=log)
        return browser.open_browser(log=log)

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
                mode = self.params.get("mode", "api")
                if mode == "api":
                    common = excel_io.read_common_params(self.params["excel"])
                    try:
                        result = api.dispatch_make(rows, common=common, session_file=session_file,
                                                   progress=self.on_progress,
                                                   log=lambda m: self.on_progress(0, 0, m))
                    except api.ApiError as e:
                        self.on_progress(0, 0, f'API 直连失败（{e}），自动回退「浏览器模拟」...')
                        _check_session(session_file)
                        with self._open_browser() as (page, ctx):
                            result = dispatcher.dispatch_batch(page, rows, progress=self.on_progress)
                else:
                    # 浏览器模拟：DOM 自动化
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
                mode = self.params.get("mode", "api")
                if mode == "api":
                    # API 直连（快）：自动续期 token → 解析 ID → SM4 加密 → batchApply
                    try:
                        result = api.batch_make(rows, common, session_file=session_file,
                                                progress=self.on_progress,
                                                log=lambda m: self.on_progress(0, 0, m))
                    except api.ApiError as e:
                        # 系统性失败（如平台换 key）且尚无成功记录 → 自动回退浏览器模式
                        self.on_progress(0, 0, f'API 直连失败（{e}），自动回退「浏览器模拟」...')
                        _check_session(session_file)
                        with self._open_browser() as (page, ctx):
                            result = dispatcher.batch_make(page, rows, common=common,
                                                           progress=self.on_progress)
                else:
                    # 浏览器模拟（回退）：DOM 自动化
                    _check_session(session_file)
                    with self._open_browser() as (page, ctx):
                        result = dispatcher.batch_make(page, rows, common=common,
                                                       progress=self.on_progress)
                # 记录「函证编号 → 制作时模板参数」到注册表（供函证状态管理关联）
                try:
                    status_manager.record_results(result, rows)
                except Exception:
                    pass
            elif self.task == "query":
                _check_session(session_file)
                with self._open_browser() as (page, ctx):
                    result = query.query_to_excel(page)
            elif self.task == "batch_download":
                companies = excel_io.read_company_list(self.params["excel"])
                if not companies:
                    raise RuntimeError("未读取到公司清单，"
                                       "请使用公司清单模板（templates/公司清单模板.xlsx）")
                mode = self.params.get("mode", "api")
                if mode == "api":
                    # API 直连（快）：列表接口归类 + batchDownLoad 下载 ZIP
                    try:
                        result = downloader.batch_download_by_company_api(
                            companies, progress=self.on_progress, session_file=session_file)
                    except api.ApiError as e:
                        self.on_progress(0, 0, f'API 直连失败（{e}），自动回退「浏览器模拟」...')
                        _check_session(session_file)
                        with self._open_browser() as (page, ctx):
                            result = downloader.batch_download_by_company(
                                page, companies, progress=self.on_progress)
                    except Exception as e:
                        # 其它异常（token 失效等）也回退浏览器模拟，避免下载中断
                        self.on_progress(0, 0, f'API 直连异常（{e}），自动回退「浏览器模拟」...')
                        _check_session(session_file)
                        with self._open_browser() as (page, ctx):
                            result = downloader.batch_download_by_company(
                                page, companies, progress=self.on_progress)
                else:
                    # 浏览器模拟（回退）：DOM 自动化
                    _check_session(session_file)
                    with self._open_browser() as (page, ctx):
                        result = downloader.batch_download_by_company(
                            page, companies, progress=self.on_progress)
            elif self.task == "scrape":
                # 优先 API 抓取（快）；失败回退浏览器 DOM 抓取
                try:
                    result = scraper.scrape_bank_info_api(
                        session_file=session_file,
                        progress=self.on_progress,
                        log=lambda m: self.on_progress(0, 0, m))
                except Exception as e:
                    self.on_progress(0, 0, f'API 抓取失败（{e}），回退浏览器抓取...')
                    _check_session(session_file)
                    with self._open_browser() as (page, ctx):
                        result = scraper.scrape_bank_info(page)
            elif self.task == "status_refresh":
                # 函证状态管理：按筛选拉平台函证 → 用编号关联制作时模板参数 → 增量同步输出
                result = status_manager.refresh(
                    filters=self.params.get("filters"),
                    session_file=session_file,
                    progress=self.on_progress,
                    log=lambda m: self.on_progress(0, 0, m))
            # 制函类任务：把失败行在原模板中标红（便于核对/修正）
            if self.task in ("dispatch", "batch_make"):
                # 测试模式：记录制函成功的函证编号，供关闭测试模式时精确删除
                try:
                    from core import test_mode
                    if test_mode.is_enabled():
                        serials = [r.get("函证编号") for r in (result or [])
                                   if r.get("函证编号")]
                        n = test_mode.record_serials(serials)
                        if n:
                            self.on_progress(0, 0, f'[测试模式] 已记录 {n} 条函证编号，关闭时将自动删除')
                except Exception as e:
                    self.on_progress(0, 0, f'[测试模式] 记录编号异常：{e}')
                try:
                    failed = [r.get("银行账号") for r in (result or [])
                              if r.get("状态") != "成功"]
                    n = excel_io.mark_failed_rows(self.params["excel"], failed)
                    if n:
                        self.on_progress(0, 0, f'已在模板中标红 {n} 行失败项')
                except Exception as e:
                    self.on_progress(0, 0, f'标红失败行异常：{e}')
            self.on_done(True, result)
        except Exception as e:
            self.on_done(False, f"{type(e).__name__}: {e}")