# -*- coding: utf-8 -*-
"""Auto Bank-Confirmation GUI（customtkinter，暖奶油单色）
设计文档: docs/ARCHITECTURE.md 板块十二（GUI）
职责: 主界面(登录常驻顶栏 + Tabview 功能面板 + 日志区)。
     新增功能: FUNCTIONS 注册表 + App.on_* 方法(见 ARCHITECTURE.md 扩展指南)。
     线程安全: Worker 只入 ui_queue, 主线程 _poll_ui 轮询执行。
     图标方案: title('') + 顶层 hwnd(GetParent) 设类图标NULL + WM_SETICON(BIG=照片,SMALL=0)。
"""
import queue
import threading
import time
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

from core import accounts, config, template_manager
from gui.worker import Worker


# ---- 暖奶油单色配色（excel-set 风格）----
BG     = '#F5F3EF'   # 窗口背景
SURF   = '#FCFBF9'   # 表面/卡片
ACC    = '#E8E4DE'   # 强调面（主按钮/选中态）
ACC_H  = '#DDD8D0'   # 悬停
TEXT   = '#2D2A26'   # 主文字
SUB    = '#78716C'   # 次级文字
BORDER = '#E7E3DE'   # 边框
INPUT  = '#F0EDE8'   # 输入框底

# 会话状态点（中性暖灰，无彩色）
DOT_ON = TEXT
DOT_OFF = SUB

# 日志文字前缀：状态用文字区分，不用彩色符号
LOG_PREFIX = {
    "info": "",
    "prog": "进度 ",
    "ok": "完成，",
    "err": "失败，",
    "warn": "提示，",
}

ctk.set_appearance_mode('light')
ctk.set_default_color_theme('blue')


# ---- 功能定义（第 1 项为常驻登录，其余为 tab；items 表示合并到同一 tab 的多个功能）----
FUNCTIONS = [
    {"nav": "登录并保存会话", "title": "登录并保存会话",
     "handler": "on_login", "persistent": True},
    {
        "nav": "发函管理",
        "tab": "发函管理",
        "items": [
            {
                "title": "批量发函（逐条制函）",
                "desc": "按发函清单逐条自动制作函证。清单需含「询证开始日期 / 询证结束日期」列。",
                "template": config.DISPATCH_TEMPLATE,
                "action": "开始执行",
                "handler": "on_dispatch",
            },
            {
                "title": "批量制函（一窗口多函证）",
                "desc": "一窗口多函证批量生成，保存为待提交状态，不会实际提交。",
                "template": config.BATCH_MAKE_TEMPLATE,
                "action": "开始执行",
                "handler": "on_batch_make",
            },
        ],
    },
    {
        "nav": "函证管理",
        "tab": "函证管理",
        "items": [
            {
                "title": "查询回函情况",
                "desc": "自动查询当前账户的回函情况，并导出到 Excel。",
                "action": "开始查询",
                "handler": "on_query",
            },
            {
                "title": "批量下载（按公司归档）",
                "desc": "按公司清单逐个筛选下载，ZIP 按公司归档。先清空筛选区再筛选。",
                "template": config.COMPANY_LIST_TEMPLATE,
                "action": "开始执行",
                "handler": "on_batch_download",
            },
            {
                "title": "抓取银行信息",
                "desc": "抓取银行信息专区数据，供制函或查询使用。",
                "action": "开始抓取",
                "handler": "on_scrape",
            },
        ],
    },
]

# 两步功能（选模板 → 执行）的模板映射
TEMPLATE_FUNCS = {
    "on_dispatch": (config.DISPATCH_TEMPLATE, "选择发函清单模板（函证制作/逐条制函）"),
    "on_batch_make": (config.BATCH_MAKE_TEMPLATE, "选择批量制函模板（一窗口多函证）"),
    "on_batch_download": (config.COMPANY_LIST_TEMPLATE, "选择公司清单模板（批量下载按公司筛选）"),
}

# ---- 多账号制函：每个账号行下拉框选功能，底部「一键运行」并行执行 ----
# 功能键 = accounts 模板键 = Worker task 名（dispatch / batch_make）
MULTI_BTN_LABELS = {
    "dispatch": "发函清单",
    "batch_make": "批量制函",
}
MULTI_EXEC_LABELS = {
    "dispatch": "逐条制函",
    "batch_make": "批量制函",
}
# 显示名 → 功能键（下拉框读取用）
MULTI_EXEC_KEYS = {v: k for k, v in MULTI_EXEC_LABELS.items()}
MULTI_TEMPLATE_INFO = {
    "dispatch": (config.DISPATCH_TEMPLATE, "选择发函清单模板（逐条制函）"),
    "batch_make": (config.BATCH_MAKE_TEMPLATE, "选择批量制函模板（一窗口多函证）"),
}


class App:
    def __init__(self, root: ctk.CTk):
        self.root = root
        root.title("")  # 标题栏不显示程序名称
        root.geometry("1050x720")
        root.minsize(950, 600)
        root.configure(fg_color=BG)
        # 标题栏彻底隐藏图标 + 任务栏图标=exe 照片：
        # 关键：root.winfo_id() 返回的是 Tk 子窗口，真正可见顶层(TkTopLevel)
        # 是 GetParent(winfo_id)。所有图标设置必须发给顶层窗口才生效。
        # 1) 顶层类图标置 NULL（防止标题栏回退到 exe 资源图标）
        # 2) WM_SETICON SMALL=NULL（标题栏无图标）、BIG=照片（任务栏图标）
        # 3) title 为空（标题栏无程序名称）
        try:
            import ctypes
            from pathlib import Path

            _WM_SETICON = 0x0080
            _ICON_SMALL = 0
            _ICON_BIG = 1
            _GCLP_HICON = -14
            _GCLP_HICONSM = -34
            _LR_LOADFROMFILE = 0x00000010
            _IMAGE_ICON = 1

            def _hide_titlebar_icon():
                try:
                    u = ctypes.windll.user32
                    hwnd = u.GetParent(root.winfo_id())  # 真正顶层窗口
                    # 类图标 NULL：标题栏无图标可回退
                    u.SetClassLongPtrW(hwnd, _GCLP_HICONSM, 0)
                    u.SetClassLongPtrW(hwnd, _GCLP_HICON, 0)
                    # 任务栏 BIG = 照片图标
                    ico = str(config.ICON_FILE)
                    hicon = 0
                    if Path(ico).exists():
                        hicon = u.LoadImageW(None, ico, _IMAGE_ICON, 0, 0, _LR_LOADFROMFILE)
                    if hicon:
                        u.SendMessageW(hwnd, _WM_SETICON, _ICON_BIG, hicon)
                    # 标题栏 SMALL 移除
                    u.SendMessageW(hwnd, _WM_SETICON, _ICON_SMALL, 0)
                except Exception:
                    pass

            root.after(100, _hide_titlebar_icon)
            root.after(500, _hide_titlebar_icon)
            root.after(1500, _hide_titlebar_icon)  # 多重保险，防止 Tk 之后覆盖
        except Exception:
            pass
        config.ensure_dirs()

        # 字体（Segoe UI，克制的粗细梯度）
        self.fh = ctk.CTkFont(family="Segoe UI", size=13, weight="bold")
        self.fb = ctk.CTkFont(family="Segoe UI", size=12)
        self.fs = ctk.CTkFont(family="Segoe UI", size=11)
        self.fxs = ctk.CTkFont(family="Segoe UI", size=10)

        self.selected = {}        # handler -> 已选模板名
        self.run_buttons = {}     # handler -> 「开始执行」按钮
        self.path_labels = {}     # handler -> 模板名标签
        self.template_menus = {}  # handler -> 模板下拉框

        # tkinter 线程安全: Worker 线程只入队, 主线程轮询执行 UI 更新
        self.ui_queue = queue.Queue()

        self._build_topbar()
        self._build_content()
        self._build_logbar()
        self._refresh_template_menus()
        self._refresh_session()
        self.root.after(100, self._poll_ui)

    # ---------- 顶栏（会话常驻） ----------
    def _build_topbar(self):
        hdr = ctk.CTkFrame(self.root, fg_color=SURF, corner_radius=0, height=48)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)

        inner = ctk.CTkFrame(hdr, fg_color="transparent")
        inner.pack(fill="both", padx=14, pady=6)

        # 左：标题
        ctk.CTkLabel(inner, text="Auto Bank-Confirmation", font=self.fh,
                     text_color=TEXT).pack(side="left")

        # 右：会话状态 + 登录按钮
        right = ctk.CTkFrame(inner, fg_color="transparent")
        right.pack(side="right")
        self.session_dot = ctk.CTkLabel(right, text="●", font=self.fs,
                                        text_color=DOT_OFF)
        self.session_dot.pack(side="left")
        self.session_text = ctk.CTkLabel(right, text="未登录", font=self.fs,
                                         text_color=SUB)
        self.session_text.pack(side="left", padx=(4, 12))
        self.login_btn = self._button(right, "登录", self.on_login, kind="secondary")
        self.login_btn.pack(side="left")
        # 手动刷新会话状态（重读 session.json 的 token 有效期，看真实过期情况）
        self.refresh_btn = self._button(right, "刷新", self._refresh_session, kind="secondary")
        self.refresh_btn.pack(side="left", padx=(6, 0))

    # ---------- 功能面板（Tabview 分段标签） ----------
    def _build_content(self):
        self.tabview = ctk.CTkTabview(
            self.root, fg_color=SURF, corner_radius=10,
            border_width=1, border_color=BORDER,
            segmented_button_fg_color=BG,
            segmented_button_selected_color=ACC,
            segmented_button_selected_hover_color=ACC_H,
            segmented_button_unselected_color=SURF,
            segmented_button_unselected_hover_color=INPUT,
            text_color=TEXT, text_color_disabled=SUB)
        self.tabview.pack(fill="both", expand=True, padx=12, pady=(8, 2))

        # 发函管理（合并批量发函 + 批量制函）
        self.tabview.add("发函管理")
        self._build_group_tab(self.tabview.tab("发函管理"), FUNCTIONS[1]["items"])

        # 并行发函（原多账号制函）
        self.tabview.add("并行发函")
        self._build_multi_tab()

        # 函证管理（合并查询回函 + 批量下载 + 抓取银行信息）— 倒数第二个窗口
        self.tabview.add("函证管理")
        self._build_group_tab(self.tabview.tab("函证管理"), FUNCTIONS[2]["items"])

        # 模板管理（集中管理模板 + 开户行识别写入）— 最后一个窗口
        self.tabview.add("模板管理")
        self._build_template_tab()

    def _build_group_tab(self, tab, fns):
        """在一个 tab 内构建多个功能区块（垂直排列）"""
        for fn in fns:
            self._build_tab(tab, fn)

    def _build_tab(self, tab, fn):
        body = ctk.CTkFrame(tab, fg_color="transparent")
        body.pack(fill="x", padx=16, pady=16)
        handler = fn["handler"]

        ctk.CTkLabel(body, text=fn["title"], font=self.fh,
                     text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(body, text=fn["desc"], font=self.fs, text_color=SUB,
                     justify="left", anchor="w", wraplength=760).pack(anchor="w", pady=(4, 0))

        if "template" in fn:
            self.selected[handler] = None
            self.path_labels[handler] = ctk.CTkLabel(
                body, text="模板：未选择",
                font=self.fs, text_color=SUB, anchor="w")
            self.path_labels[handler].pack(anchor="w", pady=(12, 0))

        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(anchor="w", pady=(12, 0))

        if "template" in fn:
            # 模板下拉框（数据源 = 模板管理里对应类型的模板）
            ctk.CTkLabel(row, text="模板：", font=self.fs,
                         text_color=TEXT).pack(side="left")
            self.template_menus[handler] = ctk.CTkOptionMenu(
                row, values=["（无模板）"],
                command=lambda v, h=handler: self._on_template_selected(h, v),
                font=self.fb, fg_color=INPUT, button_color=ACC,
                button_hover_color=ACC_H, text_color=TEXT,
                dropdown_fg_color=SURF, dropdown_hover_color=ACC_H,
                dropdown_text_color=TEXT, corner_radius=6,
                height=30, width=220)
            self.template_menus[handler].set("（无模板）")
            self.template_menus[handler].pack(side="left")
            self.run_buttons[handler] = self._button(
                row, fn["action"],
                command=lambda h=handler: getattr(self, h)(),
                kind="primary")
            self.run_buttons[handler].pack(side="left", padx=(8, 0))
            self._set_enabled(self.run_buttons[handler], False)
        else:
            self._button(row, fn["action"],
                         command=lambda h=handler: getattr(self, h)(),
                         kind="primary").pack(side="left")

    # ---------- 日志区（底部固定） ----------
    def _build_logbar(self):
        logf = ctk.CTkFrame(self.root, fg_color=SURF, corner_radius=10,
                            border_width=1, border_color=BORDER)
        logf.pack(fill="x", padx=12, pady=(4, 10))

        ctk.CTkLabel(logf, text="日志", font=self.fs,
                     text_color=SUB).pack(side="left", padx=(10, 6), pady=6)
        self.log = ctk.CTkTextbox(logf, height=180, fg_color=INPUT,
                                  border_color=BORDER, corner_radius=6,
                                  text_color=TEXT, font=self.fs)
        self.log.pack(side="left", fill="x", expand=True, padx=4, pady=6)
        self._button(logf, "清空", self._clear_log, kind="secondary").pack(side="right", padx=8)

    # ---------- 控件辅助 ----------
    def _button(self, parent, text, command, kind="primary", state="normal", width=None):
        if kind == "primary":
            fg, hov = ACC, ACC_H
        else:
            fg, hov = SURF, INPUT
        kw = dict(height=30, corner_radius=6, fg_color=fg, hover_color=hov,
                  text_color=TEXT, border_width=1, border_color=BORDER,
                  font=self.fb, state=state)
        if width is not None:
            kw["width"] = width
        btn = ctk.CTkButton(parent, text=text, command=command, **kw)
        btn._fg = fg
        btn._hov = hov
        return btn

    def _set_enabled(self, btn, enabled):
        if enabled:
            btn.configure(state="normal", fg_color=btn._fg,
                          hover_color=btn._hov, text_color=TEXT)
        else:
            btn.configure(state="disabled", fg_color=INPUT,
                          hover_color=INPUT, text_color=SUB)

    def _refresh_session(self):
        from core import browser
        st = browser.session_status()
        if st["status"] == "valid":
            remain = st.get("remain_min")
            self.session_dot.configure(text="●", text_color=DOT_ON)
            if remain is not None and remain < 5:
                self.session_text.configure(text=f"已登录 · 将过期({remain:.0f}分)",
                                            text_color=SUB)
            else:
                self.session_text.configure(text="已登录", text_color=TEXT)
            self.login_btn.configure(text="重新登录")
        else:
            self.session_dot.configure(text="○", text_color=DOT_OFF)
            self.session_text.configure(
                text="未登录" if st["status"] == "missing" else "会话已过期",
                text_color=SUB)
            self.login_btn.configure(text="登录")

    # ---------- 模板下拉框（数据源 = 模板管理） ----------
    def _refresh_template_menus(self):
        """刷新所有功能 tab 的模板下拉框（列出模板管理里的全部模板，不分类）"""
        all_names = [t["name"] for t in template_manager.list_templates()]
        for handler in TEMPLATE_FUNCS:
            menu = self.template_menus.get(handler)
            if menu is None:
                continue
            menu.configure(values=all_names or ["（无模板）"])
            cur = self.selected.get(handler)
            if cur in all_names:
                menu.set(cur)
            else:
                menu.set("（无模板）")
                self.selected[handler] = None
                self.path_labels[handler].configure(text="模板：未选择", text_color=SUB)
                self._set_enabled(self.run_buttons[handler], False)

    def _on_template_selected(self, handler, name):
        if not name or name == "（无模板）":
            self.selected[handler] = None
            self.path_labels[handler].configure(text="模板：未选择", text_color=SUB)
            self._set_enabled(self.run_buttons[handler], False)
            return
        self.selected[handler] = name
        self.path_labels[handler].configure(text=f"模板：{name}", text_color=TEXT)
        self._set_enabled(self.run_buttons[handler], True)

    # ---------- 日志 ----------
    def _poll_ui(self):
        """主线程轮询 UI 队列（Worker 线程只入队，此处执行真正的控件更新）"""
        try:
            while True:
                fn, args = self.ui_queue.get_nowait()
                try:
                    fn(*args)
                except Exception:
                    pass
        except queue.Empty:
            pass
        self.root.after(100, self._poll_ui)

    def _log(self, msg, status="info"):
        self.ui_queue.put((self._log_impl, (msg, status)))

    def _log_impl(self, msg, status="info"):
        prefix = LOG_PREFIX.get(status, "")
        self.log.configure(state="normal")
        self.log.insert("end", f"{prefix}{msg}\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _progress(self, i, total, r, prefix=""):
        # r 是 {银行账号, 状态, 失败原因} 或 {公司名: {...}}；total=0 时只显示详情
        if isinstance(r, dict):
            acct = r.get("银行账号", "") or list(r.keys())[0] if r else ""
            st = r.get("状态", "")
            reason = r.get("失败原因", "")
            parts = [str(acct), str(st)]
            if reason:
                parts.append(str(reason))
            detail = "，".join(x for x in parts if x)
            if total:
                self._log(f"{prefix}{i}/{total}，{detail}", status="prog")
            else:
                self._log(f"{prefix}{detail}", status="prog")
        else:
            if total:
                self._log(f"{prefix}{i}/{total}，{r}", status="prog")
            else:
                self._log(f"{prefix}{r}", status="prog")

    def _done(self, ok, result, prefix=""):
        if ok:
            # result 是任务结果（list 或 str）
            if isinstance(result, list):
                total = len(result)
                ok_n = sum(1 for x in result if x.get("状态") == "成功")
                fail_n = total - ok_n
                self._log(f"{prefix}任务完成，共 {total} 条，成功 {ok_n} 条，失败 {fail_n} 条",
                          status="ok")
            else:
                self._log(f"{prefix}任务完成，{result}", status="ok")
        else:
            self._log(f"{prefix}任务失败，{result}", status="err")

    def _clear_log(self):
        self.ui_queue.put((self._clear_log_impl, ()))

    def _clear_log_impl(self):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    # ---------- 功能处理 ----------
    def _selected_template_path(self, handler):
        """取下拉框选中模板的文件路径；未选/文件缺失返回 None"""
        name = self.selected.get(handler)
        if not name:
            return None
        p = template_manager.get_path(name)
        if p is None:
            self._log(f"模板 [{name}] 文件不存在，请到「模板管理」重新添加", status="err")
        return p

    def on_dispatch(self):
        p = self._selected_template_path("on_dispatch")
        if not p:
            if not self.selected.get("on_dispatch"):
                self._log("请先在模板下拉框选择发函清单模板", status="warn")
            return
        self._log(f"开始批量发函，{p}")
        Worker("dispatch", {"excel": str(p)}, self._progress, self._done).start()

    def on_batch_make(self):
        p = self._selected_template_path("on_batch_make")
        if not p:
            if not self.selected.get("on_batch_make"):
                self._log("请先在模板下拉框选择批量制函模板", status="warn")
            return
        self._log("开始批量制函，一窗口多函证")
        self._log("仅点保存，函证保存为待提交状态，不会提交")
        Worker("batch_make", {"excel": str(p)}, self._progress, self._done).start()

    def on_query(self):
        self._log("开始查询回函情况")
        Worker("query", {}, self._progress, self._done).start()

    def on_batch_download(self):
        p = self._selected_template_path("on_batch_download")
        if not p:
            if not self.selected.get("on_batch_download"):
                self._log("请先在模板下拉框选择公司清单模板", status="warn")
            return
        self._log("开始批量下载，按公司清单逐个筛选下载，ZIP按公司归档")
        self._log("注意，先清空筛选区，按公司名称筛选，勾选后批量下载")
        Worker("batch_download", {"excel": str(p)}, self._progress, self._done).start()

    def on_scrape(self):
        self._log("开始抓取银行信息")
        Worker("scrape", {}, self._progress, self._done).start()

    def on_login(self):
        from core import browser

        def _run():
            try:
                self._log("准备打开浏览器")
                with browser.open_browser(storage_state=None, use_saved_session=False) as (page, ctx):
                    browser.goto(page, config.LOGIN_URL, wait=3)
                    self._log("请在浏览器中登录，登录成功后自动保存会话")
                    deadline = time.time() + 600
                    while time.time() < deadline:
                        # 用 page.evaluate 实时读 location.href + token
                        # (SPA hash 路由下 page.url 可能不实时同步)
                        logged = False
                        try:
                            info = page.evaluate(
                                "() => ({href: location.href, "
                                "token: (localStorage.getItem('token')||'')})")
                            href = info.get("href", "")
                            token = info.get("token", "")
                            logged = bool(token) and "#/login" not in href
                        except Exception:
                            time.sleep(2)
                            continue
                        if logged:
                            self._log("检测到登录，正在保存会话")
                            if browser.save_session(ctx):
                                self._log("会话已保存")
                            else:
                                self._log("会话保存失败，请重新登录", status="err")
                            self.ui_queue.put((self._refresh_session, ()))
                            return
                        time.sleep(2)
                    self._log("登录等待超时，10 分钟未检测到登录，请重新登录", status="err")
            except Exception as e:
                self._log(f"登录出错，{type(e).__name__}，{e}", status="err")

        threading.Thread(target=_run, daemon=True).start()

    # ---------- 多账号制函 ----------
    def _build_multi_tab(self):
        tab = self.tabview.tab("并行发函")

        # 顶部说明
        head = ctk.CTkFrame(tab, fg_color="transparent")
        head.pack(fill="x", padx=16, pady=(12, 0))
        ctk.CTkLabel(head, text="多账号并行制函", font=self.fh,
                     text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(head,
                     text="添加多个账号，每个账号独立登录会话并绑定自己的模板；在账号行下拉框选择功能，点「一键运行」并行执行。",
                     font=self.fs, text_color=SUB, anchor="w",
                     wraplength=780).pack(anchor="w", pady=(2, 0))

        # 账号列表（可滚动）
        self.multi_account_frame = ctk.CTkScrollableFrame(
            tab, fg_color=SURF, corner_radius=8,
            border_width=1, border_color=BORDER)
        self.multi_account_frame.pack(fill="both", expand=True, padx=16, pady=(8, 0))

        # 添加账号区
        addf = ctk.CTkFrame(tab, fg_color="transparent")
        addf.pack(fill="x", padx=16, pady=(8, 0))
        ctk.CTkLabel(addf, text="账号名：", font=self.fs,
                     text_color=TEXT).pack(side="left")
        self.multi_name_entry = ctk.CTkEntry(
            addf, width=200, height=30, font=self.fb, fg_color=INPUT,
            border_color=BORDER, corner_radius=6, text_color=TEXT,
            placeholder_text="如：账号A")
        self.multi_name_entry.pack(side="left", padx=(0, 8))
        self._button(addf, "添加账号", self.on_add_account,
                     kind="primary").pack(side="left")

        # 执行区：一键运行
        execf = ctk.CTkFrame(tab, fg_color=SURF, corner_radius=8,
                             border_width=1, border_color=BORDER)
        execf.pack(fill="x", padx=16, pady=(8, 12))
        inner = ctk.CTkFrame(execf, fg_color="transparent")
        inner.pack(fill="x", padx=12, pady=10)
        self._button(inner, "一键运行", self.on_multi_run,
                     kind="primary").pack(side="left")
        # 手动刷新所有账号的登录状态（重读各账号 session.json）
        self._button(inner, "刷新状态", self._refresh_multi,
                     kind="secondary").pack(side="left", padx=(8, 0))

        self._refresh_multi()

    def _refresh_multi(self):
        """重建账号列表（读取 accounts 最新数据）"""
        self.multi_func_menus = {}   # 账号名 -> 功能下拉框
        for w in self.multi_account_frame.winfo_children():
            w.destroy()
        amap = accounts.load_accounts()
        if not amap:
            ctk.CTkLabel(self.multi_account_frame,
                         text="暂无账号，请在下方添加账号并完成登录",
                         font=self.fs, text_color=SUB, anchor="w").pack(fill="x", pady=8)
            return
        from core import browser
        for name, acc in amap.items():
            row = ctk.CTkFrame(self.multi_account_frame, fg_color="transparent")
            row.pack(fill="x", padx=4, pady=3)

            # 登录状态点（沿用顶栏 session_dot 风格）
            st = browser.session_status(str(accounts.account_session_file(name)))
            if st["status"] == "valid":
                dot, dot_color, status_text = "●", DOT_ON, "已登录"
            elif st["status"] == "expired":
                dot, dot_color, status_text = "○", DOT_OFF, "已过期"
            else:
                dot, dot_color, status_text = "○", DOT_OFF, "未登录"

            ctk.CTkLabel(row, text=f"{dot} {name}", font=self.fb,
                         text_color=TEXT).pack(side="left", padx=(0, 4))
            ctk.CTkLabel(row, text=status_text, font=self.fxs,
                         text_color=dot_color).pack(side="left", padx=(0, 10))

            # 登录按钮：点击后才打开浏览器登录该账号
            self._button(row, "登录",
                         command=lambda n=name: self._login_multi_account(n),
                         kind="primary", width=56).pack(side="left", padx=(0, 6))

            # 模板绑定下拉框（发函清单/批量制函，列出模板管理里的全部模板）
            templates = (acc.get("templates") or {}) if isinstance(acc, dict) else {}
            all_tnames = [t["name"] for t in template_manager.list_templates()]
            for func_key, label in MULTI_BTN_LABELS.items():
                bound = templates.get(func_key)
                ctk.CTkLabel(row, text=f"{label}:", font=self.fxs,
                             text_color=SUB).pack(side="left", padx=(4, 2))
                menu = ctk.CTkOptionMenu(
                    row, values=all_tnames or ["（无模板）"],
                    command=lambda v, n=name, f=func_key: self._set_multi_template(n, f, v),
                    font=self.fxs, fg_color=INPUT, button_color=ACC,
                    button_hover_color=ACC_H, text_color=TEXT,
                    dropdown_fg_color=SURF, dropdown_hover_color=ACC_H,
                    dropdown_text_color=TEXT, corner_radius=6,
                    height=26, width=150)
                menu.set(bound if bound in all_tnames else "（无模板）")
                menu.pack(side="left", padx=(0, 6))

            # 功能下拉框：默认智能选择（只绑 dispatch → 逐条制函，其余 → 批量制函）
            default = (MULTI_EXEC_LABELS["dispatch"]
                       if templates.get("dispatch") and not templates.get("batch_make")
                       else MULTI_EXEC_LABELS["batch_make"])
            menu = ctk.CTkOptionMenu(
                row, values=list(MULTI_EXEC_LABELS.values()),
                font=self.fb, fg_color=INPUT, button_color=ACC,
                button_hover_color=ACC_H, text_color=TEXT,
                dropdown_fg_color=SURF, dropdown_hover_color=ACC_H,
                dropdown_text_color=TEXT, corner_radius=6,
                height=30, width=110)
            menu.set(default)
            menu.pack(side="left", padx=(6, 2))
            self.multi_func_menus[name] = menu

            self._button(row, "删除",
                         command=lambda n=name: self._remove_multi_account(n),
                         kind="secondary", width=48).pack(side="left")

    def on_add_account(self):
        name = self.multi_name_entry.get().strip()
        if not name:
            self._log("请输入账号显示名", status="warn")
            return
        if name in accounts.account_names():
            self._log(f"账号 [{name}] 已存在", status="warn")
            return
        accounts.add_account(name)
        self._log(f"已添加账号 [{name}]，请点击该行「登录」按钮完成登录")
        self.multi_name_entry.delete(0, "end")
        self._refresh_multi()

    def _login_multi_account(self, name):
        """账号行「登录」按钮：后台线程打开浏览器登录该账号"""
        threading.Thread(target=self._login_account_worker,
                         args=(name,), daemon=True).start()

    def _login_account_worker(self, name):
        """账号独立登录：轮询检测 token，成功后把会话保存到该账号的会话文件"""
        from core import browser
        try:
            self._log(f"[{name}] 准备打开浏览器")
            with browser.open_browser(storage_state=None, use_saved_session=False) as (page, ctx):
                browser.goto(page, config.LOGIN_URL, wait=3)
                self._log(f"[{name}] 请在浏览器中登录，登录成功后自动保存会话")
                deadline = time.time() + 600
                while time.time() < deadline:
                    logged = False
                    try:
                        info = page.evaluate(
                            "() => ({href: location.href, "
                            "token: (localStorage.getItem('token')||'')})")
                        href = info.get("href", "")
                        token = info.get("token", "")
                        logged = bool(token) and "#/login" not in href
                    except Exception:
                        time.sleep(2)
                        continue
                    if logged:
                        self._log(f"[{name}] 检测到登录，正在保存会话")
                        try:
                            ctx.storage_state(
                                path=str(accounts.account_session_file(name)))
                            self._log(f"[{name}] 会话已保存")
                        except Exception:
                            self._log(f"[{name}] 会话保存失败，请重新登录", status="err")
                        self.ui_queue.put((self._refresh_multi, ()))
                        return
                    time.sleep(2)
                self._log(f"[{name}] 登录等待超时，10 分钟未检测到登录", status="err")
        except Exception as e:
            self._log(f"[{name}] 登录出错，{type(e).__name__}，{e}", status="err")

    def _set_multi_template(self, name, func_key, template_name):
        """账号行模板下拉框选择：绑定模板管理里的模板名"""
        if not template_name or template_name == "（无模板）":
            accounts.set_template(name, func_key, None)
            self._log(f"[{name}] 已解除{MULTI_BTN_LABELS[func_key]}模板绑定")
        else:
            accounts.set_template(name, func_key, template_name)
            self._log(f"[{name}] 已绑定{MULTI_BTN_LABELS[func_key]}模板：{template_name}")

    def _remove_multi_account(self, name):
        accounts.remove_account(name)
        self._log(f"已删除账号 [{name}]")
        self._refresh_multi()

    # ---------- 模板管理 ----------
    def _build_template_tab(self):
        tab = self.tabview.tab("模板管理")
        body = ctk.CTkFrame(tab, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=12)

        # 添加模板（自动识别类型，不分类）
        top = ctk.CTkFrame(body, fg_color="transparent")
        top.pack(fill="x")
        self._button(top, "添加模板", self._tm_add, kind="primary").pack(side="left")

        # 模板列表（所有类型放一起）
        self.tm_list_frame = ctk.CTkScrollableFrame(
            body, fg_color=SURF, corner_radius=8,
            border_width=1, border_color=BORDER)
        self.tm_list_frame.pack(fill="x", pady=(10, 0))

        # 开户行识别区
        ctk.CTkLabel(body,
                     text="开户行全称识别：粘贴开户行全称（每行一个）→ 识别 → 写入模板「银行名称/开户行名称」列",
                     font=self.fs, text_color=SUB, anchor="w",
                     wraplength=780).pack(anchor="w", pady=(12, 4))
        self.tm_bank_text = ctk.CTkTextbox(body, height=80, fg_color=INPUT,
                                           border_color=BORDER, corner_radius=6,
                                           text_color=TEXT, font=self.fs)
        self.tm_bank_text.pack(fill="x")
        self._button(body, "识别", self._tm_parse, kind="primary").pack(anchor="w", pady=(6, 0))
        self.tm_preview = ctk.CTkTextbox(body, height=100, fg_color=INPUT,
                                         border_color=BORDER, corner_radius=6,
                                         text_color=TEXT, font=self.fs)
        self.tm_preview.pack(fill="x", pady=(6, 0))

        # 写入目标模板
        wrow = ctk.CTkFrame(body, fg_color="transparent")
        wrow.pack(anchor="w", pady=(8, 0))
        ctk.CTkLabel(wrow, text="写入目标模板：", font=self.fs,
                     text_color=TEXT).pack(side="left")
        self.tm_write_menu = ctk.CTkOptionMenu(
            wrow, values=["（无模板）"],
            font=self.fb, fg_color=INPUT, button_color=ACC,
            button_hover_color=ACC_H, text_color=TEXT,
            dropdown_fg_color=SURF, dropdown_hover_color=ACC_H,
            dropdown_text_color=TEXT, corner_radius=6, height=30, width=220)
        self.tm_write_menu.set("（无模板）")
        self.tm_write_menu.pack(side="left", padx=(0, 12))
        self._button(wrow, "写入模板", self._tm_write, kind="primary").pack(side="left")

        self._tm_refresh_list()

    def _tm_refresh_list(self):
        """刷新模板列表 + 写入目标下拉框（所有类型放一起）"""
        for w in self.tm_list_frame.winfo_children():
            w.destroy()
        tpls = template_manager.list_templates()
        if not tpls:
            ctk.CTkLabel(self.tm_list_frame, text="暂无模板，点「添加模板」从本地 Excel 添加",
                         font=self.fs, text_color=SUB, anchor="w").pack(fill="x", pady=6)
        else:
            for t in tpls:
                row = ctk.CTkFrame(self.tm_list_frame, fg_color="transparent")
                row.pack(fill="x", padx=4, pady=2)
                ctk.CTkLabel(row, text=t["name"], font=self.fb,
                             text_color=TEXT).pack(side="left")
                type_label = {"dispatch": "发函清单", "batch_make": "批量制函",
                              "batch_download": "公司清单"}.get(t.get("type", ""), "")
                if type_label:
                    ctk.CTkLabel(row, text=f"[{type_label}]", font=self.fxs,
                                 text_color=SUB).pack(side="left", padx=(8, 0))
                ctk.CTkLabel(row, text=f"（{t.get('created_at', '')[:10]}）",
                             font=self.fxs, text_color=SUB).pack(side="left", padx=(8, 0))
                self._button(row, "删除",
                             command=lambda n=t["name"]: self._tm_remove(n),
                             kind="secondary", width=48).pack(side="right")
        # 写入目标下拉框（所有模板）
        names = [t["name"] for t in tpls]
        self.tm_write_menu.configure(values=names or ["（无模板）"])
        cur = self.tm_write_menu.get()
        if cur not in names:
            self.tm_write_menu.set("（无模板）")

    def _tm_add(self):
        """添加模板：选择本地 Excel → 自动识别类型 → 复制到模板目录并注册"""
        p = filedialog.askopenfilename(
            title="选择模板文件（自动识别类型）",
            initialdir=str(config.TEMPLATES_DIR),
            filetypes=[("Excel", "*.xlsx")])
        if not p:
            return
        name = Path(p).stem
        try:
            ttype = template_manager.detect_template_type(p)
            final_name = template_manager.add_template(name, ttype, p)
            type_label = {"dispatch": "发函清单", "batch_make": "批量制函",
                          "batch_download": "公司清单"}.get(ttype, ttype)
            self._log(f"添加成功：模板 [{final_name}]（类型：{type_label}）", status="ok")
        except Exception as e:
            self._log(f"添加失败：{e}", status="err")
            return
        self._tm_refresh_list()
        self._refresh_template_menus()
        self._refresh_multi()

    def _tm_remove(self, name):
        if template_manager.remove_template(name):
            self._log(f"已删除模板 [{name}]")
        self._tm_refresh_list()
        self._refresh_template_menus()
        self._refresh_multi()

    def _tm_parse(self):
        """解析文本框内容 → 预览拆分结果"""
        text = self.tm_bank_text.get("1.0", "end")
        rows = template_manager.parse_bank_lines(text)
        if not rows:
            self._log("请先粘贴开户行全称（每行一个）", status="warn")
            return
        self._tm_parsed_rows = rows
        lines = [f"{r['原始']}  →  银行名称={r['银行名称']} | 开户行名称={r['开户行名称']}"
                 for r in rows]
        self.tm_preview.configure(state="normal")
        self.tm_preview.delete("1.0", "end")
        self.tm_preview.insert("end", "\n".join(lines))
        self.tm_preview.configure(state="disabled")
        self._log(f"已识别 {len(rows)} 条开户行全称")

    def _tm_write(self):
        """把识别结果写入当前选中的写入目标模板（追加行，不覆盖已有数据）"""
        rows = getattr(self, "_tm_parsed_rows", None)
        if not rows:
            self._log("写入失败：请先点「识别」生成识别结果", status="err")
            return
        name = self.tm_write_menu.get()
        if not name or name == "（无模板）":
            self._log("写入失败：请先选择写入目标模板", status="err")
            return
        p = template_manager.get_path(name)
        if p is None:
            self._log(f"写入失败：模板 [{name}] 文件不存在", status="err")
            return
        try:
            n, start = template_manager.write_bank_names(p, rows)
            self._log(f"写入成功：已向模板 [{name}] 追加 {n} 行（从第 {start} 行开始）",
                      status="ok")
        except Exception as e:
            self._log(f"写入失败：{e}", status="err")

    def _acct_callbacks(self, name):
        """为账号包装进度/完成回调，日志带账号前缀"""
        prefix = f"[{name}] "

        def prog(i, total, r):
            self._progress(i, total, r, prefix=prefix)

        def done(ok, result):
            self._done(ok, result, prefix=prefix)

        return prog, done

    def on_multi_run(self):
        """一键运行：遍历账号，按各账号下拉框选择的功能并行执行"""
        names = accounts.account_names()
        if not names:
            self._log("暂无账号，请先添加账号", status="warn")
            return
        from core import browser
        started = 0
        for name in names:
            menu = self.multi_func_menus.get(name)
            if menu is None:
                continue
            func_name = menu.get()
            func_key = MULTI_EXEC_KEYS[func_name]
            acc = accounts.get_account(name)
            if not acc:
                continue
            template = (acc.get("templates") or {}).get(func_key)
            if not template:
                self._log(f"[{name}] 未绑定{MULTI_BTN_LABELS[func_key]}模板，跳过",
                          status="warn")
                continue
            template_path = template_manager.get_path(template)
            if template_path is None:
                self._log(f"[{name}] 模板 [{template}] 文件不存在，请到「模板管理」重新添加，跳过",
                          status="warn")
                continue
            st = browser.session_status(str(accounts.account_session_file(name)))
            if st["status"] != "valid":
                reason = "未登录" if st["status"] == "missing" else "会话过期"
                self._log(f"[{name}] {reason}，跳过", status="warn")
                continue
            self._log(f"[{name}] 开始{func_name}")
            prog, done = self._acct_callbacks(name)
            Worker(func_key, {"excel": str(template_path), "account": name},
                   prog, done, account=name).start()
            started += 1
        if started == 0:
            self._log("没有可启动的账号（检查会话与模板绑定）", status="warn")
        else:
            self._log(f"共启动 {started} 个账号并行执行")


def main():
    root = ctk.CTk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()