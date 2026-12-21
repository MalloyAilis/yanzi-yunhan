# -*- coding: utf-8 -*-
"""雁字云函 GUI（customtkinter，暖奶油单色）
职责: 主界面(登录常驻顶栏 + Tabview 功能面板 + 日志区)。
     新增功能: FUNCTIONS 注册表 + App.on_* 方法（见本文件 FUNCTIONS 注册表与 App.on_* 方法）。
     线程安全: Worker 只入 ui_queue, 主线程 _poll_ui 轮询执行。
     图标方案: title('') + 顶层 hwnd(GetParent) 设类图标NULL + WM_SETICON(BIG=照片,SMALL=0)。
"""
import json
import os
import queue
import threading
import time
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from core import config, template_manager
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
                "title": "函证制作",
                "desc": "按发函清单逐条自动制作函证。清单需含「询证开始日期 / 询证结束日期」列。",
                "template": config.DISPATCH_TEMPLATE,
                "action": "开始执行",
                "handler": "on_dispatch",
            },
            {
                "title": "批量制函",
                "desc": "一窗口多函证批量生成，保存为待提交状态，不会实际提交。",
                "template": config.BATCH_MAKE_TEMPLATE,
                "action": "开始执行",
                "handler": "on_batch_make",
            },
        ],
    },
]

# 两步功能（选模板 → 执行）的模板映射
TEMPLATE_FUNCS = {
    "on_dispatch": (config.DISPATCH_TEMPLATE, "选择发函清单模板"),
    "on_batch_make": (config.BATCH_MAKE_TEMPLATE, "选择批量制函模板"),
    "on_batch_download": (config.COMPANY_LIST_TEMPLATE, "选择公司清单模板"),
}

# 批量下载功能定义（挂在「函证解密」标签页上部，下载后自动解密）
DOWNLOAD_FN = {
    "title": "批量下载（自动解密）",
    "desc": "下载回函并解密。",
    "template": config.COMPANY_LIST_TEMPLATE,
    "action": "开始下载并解密",
    "handler": "on_batch_download",
}

# 顶栏会话控件：左段「登录」按钮 + 右段小箭头下拉（动作菜单，选中即执行）
# 下拉只列次要动作，「登录」由左段按钮承担，故不出现在候选中
SESSION_MENU_VALUES = ["断开登录", "打开网站"]
SESSION_MENU_EMPTY = ""  # 下拉箭头段平时不显示文字，只露箭头


def _adaptive_window(screen_w: int, screen_h: int):
    """按屏幕尺寸算窗口 (w, h, x, y) 与最小尺寸，供 App 自适应使用（单位：逻辑像素）。

    小屏 / 高缩放下避免窗口比屏幕还大而被裁切：先按屏幕留边，再落下限，最后不超屏幕。
    屏幕尺寸传入 0 或异常值时由调用方兜底，不在此处理。
    """
    w = min(1050, screen_w - 80)           # 目标宽：不超过 屏宽 - 80
    h = min(720, screen_h - 120)           # 目标高：不超过 屏高 - 120
    w = max(w, 800)                        # 下限，避免算出过小的窗口
    h = max(h, 560)
    w = min(w, screen_w)                   # 再确保不大于屏幕
    h = min(h, screen_h)
    x = max((screen_w - w) // 2, 0)        # 水平居中
    y = max((screen_h - h) // 2 - 20, 0)   # 垂直居中略上移（底部有任务栏），不为负
    min_w = min(800, screen_w)             # 最小尺寸也跟着收紧，不超过屏幕
    min_h = min(560, screen_h)
    return w, h, x, y, min_w, min_h


class App:
    def __init__(self, root: ctk.CTk):
        self.root = root
        root.title("")  # 标题栏不显示程序名称
        # --- TEMP DPI PROBE (remove later) ---
        try:
            from customtkinter import ScalingTracker as _ST
            import os as _os, sys as _sys, datetime as _dt
            _lp = _os.path.join(_os.environ.get("TEMP", "."), "ppt-maker")
            _os.makedirs(_lp, exist_ok=True)
            _lf = _os.path.join(_lp, "dpi_probe.txt")

            def _probe(tag, r=root):
                try:
                    with open(_lf, "a", encoding="utf-8") as f:
                        f.write(f"{_dt.datetime.now().strftime('%H:%M:%S.%f')} frozen={getattr(_sys, 'frozen', False)} "
                                f"[{tag}] dpi={_ST.get_window_dpi_scaling(r)} win={_ST.get_window_scaling(r)} "
                                f"screen={r.winfo_screenwidth()}x{r.winfo_screenheight()}\n")
                except Exception:
                    pass
            _probe("before-geometry")
            root.after(0, lambda: _probe("after0"))
            root.after(300, lambda: _probe("after300"))
        except Exception:
            pass
        # 窗口尺寸按屏幕自适应，避免小屏/高缩放下窗口超出屏幕被裁切
        try:
            _sw = root.winfo_screenwidth()
            _sh = root.winfo_screenheight()
        except Exception:
            _sw = _sh = 0
        if _sw > 0 and _sh > 0:
            _w, _h, _x, _y, _minw, _minh = _adaptive_window(_sw, _sh)
            root.geometry(f"{_w}x{_h}+{_x}+{_y}")
            root.minsize(_minw, _minh)
        else:                              # 兜底：拿不到屏幕尺寸就用原默认值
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
        self.global_api_switch = None  # 顶栏全局 API/浏览器模拟开关

        # 顶栏会话控件（左段登录按钮 + 右段下拉，_build_topbar 中创建）
        self.session_login_btn = None
        self.session_menu = None
        self.settings_btn = None

        # 设置面板引用（CTkToplevel，单例，关闭后置 None）
        self.settings_win = None
        self.test_mode_var = None  # 测试模式开关变量（BooleanVar）
        self.settings_update_btn = None  # 设置面板里的「检查更新」按钮
        self.pending_update = None       # 已检查到但尚未安装的 UpdateResult

        # tkinter 线程安全: Worker 线程只入队, 主线程轮询执行 UI 更新
        self.ui_queue = queue.Queue()

        self._build_topbar()
        self._build_content()
        self._build_logbar()
        self._refresh_template_menus(silent=True)
        self._refresh_session()
        self.root.after(100, self._poll_ui)
        self._start_compat_check()  # 启动时自检平台前端是否变化
        # 浏览器解析提示（系统 Chrome/Edge 优先，跨电脑自动探测）
        try:
            from core import browser as _b
            self._log(f"[浏览器] 本次将使用：{_b.describe_browser()}")
        except Exception:
            pass
        # 若已有有效会话，顺带做写入自检（否则等登录成功后触发）
        try:
            from core import browser as _b
            if _b.session_status().get("status") == "valid":
                self._run_write_selfcheck()
        except Exception:
            pass

    # ---------- 顶栏（会话常驻） ----------
    def _build_topbar(self):
        hdr = ctk.CTkFrame(self.root, fg_color=SURF, corner_radius=0, height=48)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)

        inner = ctk.CTkFrame(hdr, fg_color="transparent")
        inner.pack(fill="both", padx=14, pady=6)

        # 左：标题
        ctk.CTkLabel(inner, text="雁字云函", font=self.fh,
                     text_color=TEXT).pack(side="left")
        # 左：版本号（v1.0.0），紧跟标题，弱化显示
        try:
            self.version_label = ctk.CTkLabel(
                inner, text=f"v{config.APP_VERSION}", font=self.fxs,
                text_color=SUB)
            self.version_label.pack(side="left", padx=(6, 0))
        except Exception:
            self.version_label = None
        # 左：平台自检提示（启动时自动检查前端是否变化）
        self.compat_text = ctk.CTkLabel(inner, text="自检中…", font=self.fxs,
                                        text_color=SUB)
        self.compat_text.pack(side="left", padx=(12, 0))
        # 左：写入自检提示（登录后自动试写 1 条并删除）
        self.write_text = ctk.CTkLabel(inner, text="", font=self.fxs, text_color=SUB)
        self.write_text.pack(side="left", padx=(10, 0))

        # 右：会话状态 + 刷新 + 会话分段控件
        right = ctk.CTkFrame(inner, fg_color="transparent")
        right.pack(side="right")
        # 全局 API/浏览器模拟开关（统一所有功能的制函/下载方式）
        self.global_api_switch = ctk.CTkSwitch(
            right, text="API 直连",
            font=self.fs, text_color=TEXT,
            fg_color=INPUT, progress_color=ACC, button_color="#ffffff",
            button_hover_color="#dddddd",
            command=self._on_global_api_switch)
        self.global_api_switch.select()  # 默认开=API 直连
        self.global_api_switch.pack(side="left", padx=(0, 8))
        self.session_dot = ctk.CTkLabel(right, text="●", font=self.fs,
                                        text_color=DOT_OFF)
        self.session_dot.pack(side="left")
        self.session_text = ctk.CTkLabel(right, text="未登录", font=self.fs,
                                         text_color=SUB)
        self.session_text.pack(side="left", padx=(4, 10))
        # 浏览器风格刷新：小方形图标按钮，只显示圆形箭头 glyph
        self.refresh_btn = self._button(right, "↻", self._refresh_session,
                                        kind="secondary", width=34)
        self.refresh_btn.configure(font=ctk.CTkFont(family="Segoe UI", size=15))
        self.refresh_btn.pack(side="left")
        # 会话分段控件：左段「登录」按钮（点即登录，文字随状态变化）+ 右段小箭头下拉
        # 两段紧贴拼成一体；下拉只含次要动作（断开登录 / 打开网站），不含「登录」
        self.session_login_btn = self._button(right, "登录", self.on_login,
                                              kind="secondary", width=76)
        self.session_login_btn.pack(side="left", padx=(6, 0))
        self.session_menu = ctk.CTkOptionMenu(
            right, values=SESSION_MENU_VALUES,
            command=self._on_session_action,
            font=self.fb, fg_color=SURF, button_color=ACC,
            button_hover_color=ACC_H, text_color=TEXT,
            dropdown_fg_color=SURF, dropdown_hover_color=ACC_H,
            dropdown_text_color=TEXT, corner_radius=6,
            height=30, width=32, dynamic_resizing=False)
        self.session_menu.set(SESSION_MENU_EMPTY)  # 平时只露箭头
        self.session_menu.pack(side="left")
        # 设置图标按钮（最右段：点击打开设置面板，测试模式 / 检查更新）
        self.settings_btn = self._button(right, "⚙", self.on_open_settings,
                                         kind="secondary", width=34)
        # 用 Segoe UI Symbol 字体渲染齿轮，避免在默认字体下把 ⚙ 显示成「花」
        self.settings_btn.configure(
            font=ctk.CTkFont(family="Segoe UI Symbol", size=14))
        self.settings_btn.pack(side="right", padx=(8, 0))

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
        self._build_open_folder_row(self.tabview.tab("发函管理"))

        # 函证状态（独立标签页）
        self.tabview.add("函证状态")
        self._build_status_tab()
        self._build_open_folder_row(self.tabview.tab("函证状态"))

        # 函证解密（内置国密 SM2/SM4/SM3 批量自动化解密）
        self.tabview.add("函证解密")
        self._build_encdec_tab()

        # 删除待提交函证（护栏：仅待提交 + 预览确认）
        self.tabview.add("删除函证")
        self._build_delete_tab()

    def on_open_template_folder(self):
        """打开模板文件夹（templates/）——模板即该目录下的 xlsx 文件。"""
        try:
            import os
            config.TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(str(config.TEMPLATES_DIR))
        except Exception as e:
            self._log(f"打开模板文件夹失败：{e}", status="err")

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
            # 模板下拉框（数据源 = templates/ 文件夹下的 xlsx）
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
            self.session_login_btn.configure(text="重新登录")
        else:
            self.session_dot.configure(text="○", text_color=DOT_OFF)
            self.session_text.configure(
                text="未登录" if st["status"] == "missing" else "会话已过期",
                text_color=SUB)
            self.session_login_btn.configure(text="登录")

    def _on_session_action(self, choice):
        """会话下拉（只含断开登录 / 打开网站）：选中即执行，随后复位为纯箭头。"""
        if choice == "断开登录":
            self.on_logout()
        elif choice == "打开网站":
            self.on_open_site()
        # 动作菜单：执行后不保留选项文字，只露箭头
        if self.session_menu is not None:
            self.session_menu.set(SESSION_MENU_EMPTY)

    # ---------- 启动自检（平台前端是否变化） ----------
    def _start_compat_check(self):
        self.compat_text.configure(text="自检中…", text_color=SUB)
        threading.Thread(target=self._compat_worker, daemon=True).start()

    def _compat_worker(self):
        try:
            from core import compat
            r = compat.check(log=lambda m: self._log(f"[自检] {m}"))
        except Exception as e:
            r = {"changed": False, "key_ok": None, "use_browser": False,
                 "note": f"自检异常：{type(e).__name__}"}
        self.ui_queue.put((self._set_compat_status, (r,)))  # 回主线程更新顶栏
        self._log(f"[自检] {r.get('note', '')}",
                  status="warn" if r.get("use_browser") else "info")

    def _set_compat_status(self, r):
        self.compat_result = r  # 供制函时参考（前端已变则改用浏览器模式）
        self.compat_text.configure(text=f"自检：{self._compat_short(r)}",
                                   text_color=TEXT if r.get("changed") else SUB)
        # 平台前端已变化（API 直连会失败）→ 自动把全局开关切到浏览器模拟
        if r.get("use_browser"):
            self._auto_fallback_to_browser("平台前端已变化")

    @staticmethod
    def _compat_short(r):
        if r.get("use_browser"):
            return "前端已变，建议浏览器模式"
        if r.get("changed"):
            return "前端已更新（密钥未变）"
        if r.get("key_ok") is None:
            return "无法访问，未检查"
        return "正常"

    def _auto_fallback_to_browser(self, reason: str):
        """API 不可用时自动把全局开关切到「浏览器模拟」，并提示用户。

        reason: 判定 API 不可用的原因（用于日志）。
        仅在当前仍为 API 直连时执行切换，避免重复提示。
        """
        sw = getattr(self, "global_api_switch", None)
        if sw is None:
            return
        if not sw.get():
            return  # 已是浏览器模拟，无需切换
        sw.deselect()
        self._on_global_api_switch()
        self._log(f"[API 自检] {reason}，已自动切换到「浏览器模拟」", status="warn")

    # ---------- 写入自检（登录后试写 1 条并立即删除） ----------
    def _run_write_selfcheck(self):
        self.write_text.configure(text="写入自检：检查中…", text_color=SUB)
        threading.Thread(target=self._write_selfcheck_worker, daemon=True).start()

    def _write_selfcheck_worker(self):
        try:
            from core import api
            ok, msg = api.probe_write()
        except Exception as e:
            ok, msg = False, f"{type(e).__name__}: {e}"
        self.ui_queue.put((self._set_write_status, (ok, msg)))  # 回主线程更新顶栏
        self._log(f"[写入自检] {msg}", status="ok" if ok else "warn")

    def _set_write_status(self, ok, msg):
        self.write_result = {"ok": ok, "msg": msg}
        self.write_text.configure(text=f"写入自检：{'正常' if ok else '异常'}",
                                  text_color=TEXT if ok else SUB)
        # 写入自检失败 = API 直连当前不可用 → 自动切到浏览器模拟
        if not ok:
            self._auto_fallback_to_browser(f"API 写入自检失败（{msg}）")

    # ---------- 模板下拉框（数据源 = templates/ 文件夹） ----------
    def _refresh_template_menus(self, silent=False):
        """刷新所有功能 tab 的模板下拉框（列出 templates/ 下的全部 xlsx 文件）"""
        all_names = [t["name"] for t in template_manager.list_templates()]
        if not silent:
            self._log(f"已刷新模板列表：templates/ 下共 {len(all_names)} 个模板", status="ok")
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

    def _on_global_api_switch(self):
        """全局方式开关切换时更新文字：开=API 直连，关=浏览器模拟。"""
        self.global_api_switch.configure(
            text="API 直连" if self.global_api_switch.get() else "浏览器模拟")

    def _get_mode(self, handler=None) -> str:
        """读取全局方式开关状态：开=api（API 直连），关=browser（浏览器模拟）。"""
        return "api" if self.global_api_switch.get() else "browser"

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
            # result 是任务结果（list 或 dict 或 str）
            if isinstance(result, dict):
                # 按公司归档类任务（批量下载/解密）：{公司名: {状态, 下载数, 解密数, ...}}
                total = len(result)
                ok_n = sum(1 for v in result.values()
                           if isinstance(v, dict) and v.get("状态") == "成功")
                skip_n = sum(1 for v in result.values()
                             if isinstance(v, dict) and v.get("状态") == "跳过")
                fail_n = total - ok_n - skip_n
                if fail_n:
                    self._log(f"{prefix}任务完成，共 {total} 家，成功 {ok_n} 家，"
                              f"跳过 {skip_n} 家，失败 {fail_n} 家", status="ok")
                elif ok_n == 0 and skip_n:
                    self._log(f"{prefix}任务完成，共 {total} 家，全部跳过（{skip_n} 家无新增可下载）",
                              status="warn")
                else:
                    self._log(f"{prefix}任务完成，共 {total} 家，成功 {ok_n} 家，跳过 {skip_n} 家",
                              status="ok")
            elif isinstance(result, list):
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
            self._log(f"模板 [{name}] 文件不存在，请把模板放入 templates/ 文件夹（或点「templates」）", status="err")
        return p

    def on_dispatch(self):
        p = self._selected_template_path("on_dispatch")
        if not p:
            if not self.selected.get("on_dispatch"):
                self._log("请先在模板下拉框选择发函清单模板", status="warn")
            return
        mode = self._get_mode("on_dispatch")
        if mode == "api" and getattr(self, "compat_result", {}).get("use_browser"):
            self._log("[自检] 平台前端已变化，本次改用「浏览器模拟」", status="warn")
            mode = "browser"
        self._log(f"开始逐条制函（{'API 直连' if mode == 'api' else '浏览器模拟'}），仅保存待提交")
        Worker("dispatch", {"excel": str(p), "mode": mode},
               self._progress, self._done).start()

    def on_batch_make(self):
        p = self._selected_template_path("on_batch_make")
        if not p:
            if not self.selected.get("on_batch_make"):
                self._log("请先在模板下拉框选择批量制函模板", status="warn")
            return
        mode = self._get_mode("on_batch_make")
        if mode == "api" and getattr(self, "compat_result", {}).get("use_browser"):
            self._log("[自检] 平台前端已变化，本次改用「浏览器模拟」", status="warn")
            mode = "browser"
        if mode == "api":
            self._log("开始批量制函（API 直连），函证保存为待提交状态，不会提交")
        else:
            self._log("开始批量制函（浏览器模拟），仅点保存，函证保存为待提交状态，不会提交")
        Worker("batch_make", {"excel": str(p), "mode": mode},
               self._progress, self._done).start()

    def on_batch_download(self):
        p = self._selected_template_path("on_batch_download")
        if not p:
            if not self.selected.get("on_batch_download"):
                self._log("请先在模板下拉框选择公司清单模板", status="warn")
            return
        mode = self._get_mode("on_batch_download")
        if mode == "api" and getattr(self, "compat_result", {}).get("use_browser"):
            self._log("[自检] 平台前端已变化，本次改用「浏览器模拟」", status="warn")
            mode = "browser"
        self._log(f"开始批量下载（{'API 直连' if mode == 'api' else '浏览器模拟'}，"
                  f"按公司清单筛选；状态固定为「待验收」）")
        Worker("batch_download", {"excel": str(p), "mode": mode},
               self._progress, self._done).start()

    # ---------- 测试模式（开关：打开→期间制作函证编号被记录；关闭→按编号精确删除） ----------
    @staticmethod
    def _load_test_mode() -> dict:
        """读取测试模式状态文件，返回 {enabled: bool, serials: list}。"""
        from core import test_mode
        return test_mode.load_state()

    def _test_mode_enabled(self) -> bool:
        from core import test_mode
        return test_mode.is_enabled()

    def on_open_settings(self):
        """打开设置面板（单例弹窗）：测试模式开关 + 检查更新。"""
        if self.settings_win is not None and self.settings_win.winfo_exists():
            self.settings_win.lift()
            self.settings_win.focus_force()
            return
        self._build_settings_window()

    def _build_settings_window(self):
        win_w = 480
        win = ctk.CTkToplevel(self.root)
        win.title("设置")
        # 先给一个初始尺寸，内容建完后按实际需求高度自适应（见方法末尾）
        win.geometry(f"{win_w}x320")
        win.resizable(False, False)
        win.configure(fg_color=SURF)
        # 设为父窗口的 transient 子窗口：始终浮在主窗口之上，不会藏到后面
        try:
            win.transient(self.root)
        except Exception:
            pass
        self.settings_win = win
        # 置顶 + 抢焦点，确保弹出时在最前（延迟一帧等窗口真正显示后再 lift）
        win.lift()
        win.attributes("-topmost", True)
        win.focus_force()
        win.after(100, lambda: (win.lift(), win.attributes("-topmost", False)))

        def _on_close():
            self.settings_win = None
            self.settings_update_btn = None
            self.settings_update_label = None
            win.destroy()

        win.protocol("WM_DELETE_WINDOW", _on_close)

        body = ctk.CTkFrame(win, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=18, pady=18)

        # 标题
        ctk.CTkLabel(body, text="设置", font=self.fh, text_color=TEXT,
                     anchor="w").pack(anchor="w")

        # --- 测试模式区块 ---
        test_row = ctk.CTkFrame(body, fg_color="transparent")
        test_row.pack(fill="x", pady=(16, 4))
        tm_state = self._load_test_mode()
        self.test_mode_var = ctk.BooleanVar(value=bool(tm_state.get("enabled")))
        self.test_mode_switch = ctk.CTkSwitch(
            test_row, text="测试模式", variable=self.test_mode_var,
            command=self._on_test_mode_toggle,
            font=self.fb, text_color=TEXT,
            fg_color=INPUT, progress_color=ACC, button_color="#ffffff",
            button_hover_color="#dddddd")
        self.test_mode_switch.pack(side="left")

        ctk.CTkLabel(
            body,
            text="开启期间制作的函证最终不会保存。",
            font=self.fxs, text_color=SUB, justify="left", anchor="w",
            wraplength=360).pack(anchor="w", pady=(6, 0))

        # 分隔线
        ctk.CTkFrame(body, fg_color=BORDER, height=1).pack(fill="x", pady=(16, 0))

        # --- 目录设置区块 ---
        ctk.CTkLabel(body, text="目录设置", font=self.fb, text_color=TEXT,
                     anchor="w").pack(anchor="w", pady=(16, 0))

        dir_row = ctk.CTkFrame(body, fg_color="transparent")
        dir_row.pack(anchor="w", pady=(8, 0))
        self.dir_set_btn = self._button(dir_row, "选择数据目录", self.on_choose_data_dir,
                                        kind="secondary")
        self.dir_set_btn.pack(side="left")

        self.dir_set_label = ctk.CTkLabel(
            body, text="", font=self.fxs, text_color=SUB, justify="left", anchor="w",
            wraplength=400)
        self.dir_set_label.pack(anchor="w", pady=(6, 0))
        self._refresh_dir_label()

        ctk.CTkLabel(
            body,
            text="templates、output、解密函证",
            font=self.fxs, text_color=SUB, justify="left", anchor="w",
            wraplength=400).pack(anchor="w", pady=(6, 0))

        # --- 解密私钥状态区块 ---
        ctk.CTkLabel(body, text="解密私钥", font=self.fb, text_color=TEXT,
                     anchor="w").pack(anchor="w", pady=(16, 0))
        self.prikey_label = ctk.CTkLabel(
            body, text="", font=self.fxs, text_color=SUB, justify="left", anchor="w",
            wraplength=400)
        self.prikey_label.pack(anchor="w", pady=(6, 0))
        self._refresh_prikey_label()

        # 分隔线
        ctk.CTkFrame(body, fg_color=BORDER, height=1).pack(fill="x", pady=(16, 0))

        # --- 检查更新区块 ---
        ctk.CTkLabel(body, text="软件更新", font=self.fb, text_color=TEXT,
                     anchor="w").pack(anchor="w", pady=(16, 0))
        upd_row = ctk.CTkFrame(body, fg_color="transparent")
        upd_row.pack(anchor="w", pady=(8, 0))
        self.settings_update_btn = self._button(upd_row, "检查更新", self.on_check_update,
                                                kind="secondary")
        self.settings_update_btn.pack(side="left")
        self.settings_update_label = ctk.CTkLabel(
            upd_row, text=f"当前版本 v{config.APP_VERSION}", font=self.fxs,
            text_color=SUB)
        self.settings_update_label.pack(side="left", padx=(10, 0))

        # --- 按内容自适应窗口高度（原来写死 460 会裁掉底部「软件更新」区域）---
        # 文案换行行数、私钥路径长短都会影响高度，这里统一按 body 的实际需求高度定尺寸，
        # 并居中于主窗口；仅当超过屏幕可用高度时才允许手动拉高。
        try:
            win.update_idletasks()
            # winfo_* 返回物理像素，而 geometry 用的是逻辑像素（CTk 按 DPI 缩放），
            # 所以要先除以缩放系数，否则窗口会按 1.5 倍撑得过高。
            try:
                scale = ctk.ScalingTracker.get_widget_scaling(win) or 1.0
            except Exception:
                scale = 1.0
            need_h = body.winfo_reqheight() / scale + 36   # body 上下各留 18 的 pady
            max_h = win.winfo_screenheight() / scale * 0.88
            win_h = int(min(need_h, max_h))
            if need_h > max_h:
                win.resizable(False, True)
            x = self.root.winfo_x() + (self.root.winfo_width() - win_w) // 2
            y = self.root.winfo_y() + (self.root.winfo_height() - win_h) // 2
            win.geometry(f"{win_w}x{win_h}+{max(x, 0)}+{max(y, 0)}")
        except Exception:
            win.geometry(f"{win_w}x500")

    def _refresh_dir_label(self):
        """刷新目录设置里的当前数据目录显示。"""
        if not hasattr(self, "dir_set_label"):
            return
        try:
            from core import config
            cur = config.DATA_HOME
            # 标注来源：自定义 or 默认
            custom = config.load_settings().get("data_dir")
            tag = "（自定义）" if custom and str(custom).strip() else "（默认）"
            self.dir_set_label.configure(
                text=f"当前数据目录：{cur}\n{tag} 模板 / output / 解密函证 均存于此")
        except Exception:
            self.dir_set_label.configure(text="当前数据目录：读取失败")

    def on_choose_data_dir(self):
        """选择数据根目录并写入 settings.json；提示重启生效。"""
        cur = str(config.DATA_HOME)
        chosen = filedialog.askdirectory(
            title="选择数据目录（模板/output/解密函证 统一存放位置）",
            initialdir=cur if Path(cur).exists() else None)
        if not chosen:
            return
        chosen = str(Path(chosen))
        # 读取现有设置，保留其它键，只更新 data_dir
        settings = config.load_settings()
        settings["data_dir"] = chosen
        if config.save_settings(settings):
            self.dir_set_label.configure(
                text=f"当前数据目录：{chosen}\n（自定义）已保存，重启程序后生效")
            messagebox.showinfo(
                "设置已保存",
                f"数据目录已设置为：\n{chosen}\n\n"
                "模板 / output / 解密函证 将统一存放到此目录。\n"
                "请重启程序使设置生效。")
        else:
            messagebox.showerror("保存失败", "设置保存失败，请检查目录是否有写入权限。")

    def _refresh_prikey_label(self):
        """刷新解密私钥状态显示：私钥是否就位、期望位置在哪。"""
        if not hasattr(self, "prikey_label"):
            return
        try:
            from core import config
            p = config.ENCDEC_PRIKEY
            if p.exists():
                self.prikey_label.configure(
                    text=f"✅ 解密私钥已就位：{p}",
                    text_color=TEXT)
            else:
                self.prikey_label.configure(
                    text=f"⚠️ 未找到解密私钥 privateKey.pri\n"
                         f"请将私钥文件放到程序目录：{p.parent}\n"
                         f"（解密函证压缩包必需）",
                    text_color=SUB)
        except Exception:
            self.prikey_label.configure(text="解密私钥状态：读取失败")

    def _on_test_mode_toggle(self):
        """测试模式开关切换：开启时清空编号清单；关闭时按编号精确删除函证。"""
        from core import test_mode
        enabled = bool(self.test_mode_var.get())
        if enabled:
            test_mode.enable()
            self._log("测试模式已开启。", status="warn")
        else:
            serials = test_mode.disable_and_take_serials()
            if not serials:
                self._log("测试模式已关闭，没有需要删除的测试函证", status="ok")
                return
            self._log(f"测试模式已关闭，将按编号精确删除 {len(serials)} 条测试函证…")
            threading.Thread(target=self._test_mode_cleanup_worker,
                             args=(serials,), daemon=True).start()

    def _test_mode_cleanup_worker(self, serials):
        """后台：按记录的函证编号精确删除（不再按时间粗筛）。"""
        from core import api
        try:
            targets = [s for s in serials if s]
            if not targets:
                self._log("没有需要删除的测试函证", status="ok")
                return
            self._log(f"将按编号删除 {len(targets)} 条测试函证…")
            ok = 0
            for i, sn in enumerate(targets, 1):
                try:
                    api.delete_confirmation(sn)
                    ok += 1
                    self._progress(i, len(targets),
                                   {"银行账号": sn, "状态": "已删除", "失败原因": str(sn)})
                except Exception as e:
                    self._progress(i, len(targets),
                                   {"银行账号": sn, "状态": "失败", "失败原因": str(e)})
            self._log(f"测试函证删除完成，成功 {ok} 条，失败 {len(targets) - ok} 条",
                      status="ok")
        except Exception as e:
            self._log(f"删除测试函证异常，{type(e).__name__}，{e}", status="err")

    # ---------- 函证状态管理 ----------
    def on_status_refresh(self):
        filters = {}
        for k, e in getattr(self, "status_filter_entries", {}).items():
            v = e.get().strip()
            # 「状态」下拉默认「不限」视为空，不参与筛选
            if k == "statusName" and v == config.STATUS_ANY:
                continue
            if v:
                filters[k] = v
        if filters:
            self._log(f"筛选条件：{filters}")
        self._log("开始刷新函证状态（按平台筛选项拉取，输出到 output/函证状态/，不覆盖模板）")
        Worker("status_refresh", {"filters": filters}, self._progress, self._done).start()

    def _set_update_btn(self, enabled: bool):
        """统一设置「检查更新」按钮状态（按钮在设置面板内，可能未打开）。"""
        btn = getattr(self, "settings_update_btn", None)
        if btn is not None and btn.winfo_exists():
            btn.configure(state="normal" if enabled else "disabled")

    def on_check_update(self):
        """检查更新：联网比对 GitHub Release 的版本号。"""
        self._log("正在检查更新…")
        self._set_update_btn(False)
        self._set_update_label("正在检查…")

        def _run():
            from core import updater
            try:
                res = updater.check_update()
            except Exception as e:
                res = updater.UpdateResult(ok=False, message=f"检查更新异常：{e}")
            # 回主线程弹窗/显示结果
            self.ui_queue.put((self._on_update_result, (res,)))

        threading.Thread(target=_run, daemon=True).start()

    def _on_update_result(self, res):
        """主线程处理检查更新结果。"""
        self._set_update_btn(True)
        if not res.ok:
            self._log(res.message, status="warn")
            self._set_update_label("检查失败")
            messagebox.showwarning("检查更新", res.message)
            return
        if not res.has_update:
            self._log(res.message, status="ok")
            self._set_update_label(res.message)
            messagebox.showinfo("检查更新", f"{res.message}\n\n无需更新。")
            return
        # 有新版本：按钮换成「立即更新」，详细说明放弹窗（避免撑坏设置面板布局）
        self.pending_update = res
        self._log(res.message, status="ok")
        self._set_update_label(f"可更新至 v{res.latest}")
        btn = getattr(self, "settings_update_btn", None)
        if btn is not None and btn.winfo_exists():
            btn.configure(text="立即更新", command=self._do_update)
        notes = res.notes or "（本次发布未附更新说明）"
        messagebox.showinfo(
            "发现新版本",
            f"发现新版本 v{res.latest}（当前 v{res.local}）\n\n"
            f"更新内容：\n{notes}\n\n"
            "点「立即更新」后程序会自动下载并升级，"
            "期间会请求一次管理员权限。")

    def _do_update(self):
        """确认后下载 + 静默升级（安装器显示进度条）。"""
        res = self.pending_update
        if not res:
            self.on_check_update()
            return
        if not messagebox.askyesno(
                "立即更新",
                f"现在下载并升级到 v{res.latest}？\n\n"
                "下载完成后本程序会自动退出，由安装程序完成替换。",
                default="yes"):
            self._log("已取消更新", status="warn")
            return
        self._log(f"开始下载 v{res.latest}…")
        self._set_update_btn(False)
        self._set_update_label("准备下载…")

        def _run():
            from core import updater
            try:
                result = updater.run_update(
                    progress_cb=lambda text, pct: self.ui_queue.put(
                        (self._on_update_progress, (text, pct))),
                    result=res)
            except Exception as e:
                result = updater.UpdateResult(ok=False, message=f"更新异常：{e}")
            self.ui_queue.put((self._on_update_done, (result,)))

        threading.Thread(target=_run, daemon=True).start()

    def _set_update_label(self, text, color=None):
        """更新设置面板里版本/进度那行小字（面板可能已关，需判空）。"""
        lb = getattr(self, "settings_update_label", None)
        if lb is not None and lb.winfo_exists():
            lb.configure(text=text, text_color=color or SUB)

    def _on_update_progress(self, text, pct):
        """下载/校验进度回调（主线程）：完整信息进日志，面板只显示短句。"""
        self._log(f"[更新] {text}")
        if pct is not None:
            self._set_update_label(f"下载中 {pct}%")

    def _on_update_done(self, res):
        self._set_update_btn(True)
        if res.ok and res.has_update:
            self._log(f"安装程序已启动，正在升级到 v{res.latest}", status="ok")
            self._set_update_label("正在安装…")
            messagebox.showinfo(
                "开始升级",
                f"安装程序已启动，正在升级到 v{res.latest}。\n\n"
                "点击「确定」后本程序将自动退出，安装完成后会自动打开新版本。")
            # 留出安装器解压的几秒，再退出以释放 exe/_internal 下的文件占用
            self.root.after(800, self._quit_for_update)
            return
        self._set_update_btn(True)
        self._set_update_label("更新失败")
        self._log(res.message, status="err")
        messagebox.showerror("更新失败", res.message)

    def _quit_for_update(self):
        """升级前退出：先正常销毁窗口，再强制结束进程（释放被占用的 dll/exe）。"""
        try:
            self.root.destroy()
        except Exception:
            pass
        os._exit(0)

    def on_login(self):
        from core import browser

        def _run():
            try:
                self._log("准备打开浏览器")
                with browser.open_browser(storage_state=None, use_saved_session=False,
                                          log=lambda m: self._log(f"[登录] {m}")) as (page, ctx):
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
                                self._run_write_selfcheck()  # 登录成功后做写入自检
                            else:
                                self._log("会话保存失败，请重新登录", status="err")
                            self.ui_queue.put((self._refresh_session, ()))
                            return
                        time.sleep(2)
                    self._log("登录等待超时，10 分钟未检测到登录，请重新登录", status="err")
            except Exception as e:
                self._log(f"登录出错，{type(e).__name__}，{e}", status="err")

        threading.Thread(target=_run, daemon=True).start()

    def on_logout(self):
        """断开登录：服务端登出（尽力而为）+ 清除本地会话，便于重新登录。
        用于"已在别处登录导致本地会话来失效"时手动重置登录状态。"""
        if not messagebox.askyesno(
                "断开登录",
                "确认断开当前登录？\n\n断开后将清除本地会话，需重新点「登录」才能执行任务。",
                icon="warning", default="no"):
            return
        self._log("正在断开登录...")

        def _run():
            from core import api, session
            try:
                api.logout()  # 尽力而为的服务端登出（失败忽略）
            except Exception:
                pass
            session.clear_session()
            self.ui_queue.put((self._refresh_session, ()))  # 回主线程刷新顶栏状态
            self._log("已断开登录（本地会话已清除），请点「登录」重新登录", status="ok")

        threading.Thread(target=_run, daemon=True).start()

    # ---------- 打开网站（用已保存登录态） ----------
    def on_open_site(self):
        """用已保存的会话主动打开平台网站，便于查看实际情况（无需重新登录）。"""
        self._log("正在打开平台网站（使用已保存登录态）...")
        threading.Thread(target=self._open_site_worker, daemon=True).start()

    def _open_site_worker(self):
        from core import browser, config
        try:
            from core import api
            api.ensure_token(log=lambda m: self._log(f"[打开网站] {m}"))  # 先续期，保证登录态有效
        except Exception as e:
            self._log(f"[打开网站] 会话不可用（{e}），将以未登录状态打开", status="warn")
        try:
            with browser.open_browser(headless=False, use_saved_session=True) as (page, ctx):
                browser.goto(page, config.SITE, wait=2)
                self._log("[打开网站] 浏览器已打开，可直接查看；查看完毕后关闭该窗口即可", status="ok")
                deadline = time.time() + 3600  # 最长保留 1 小时
                while time.time() < deadline and not page.is_closed():
                    time.sleep(1)
        except Exception as e:
            self._log(f"[打开网站] 打开失败：{type(e).__name__}: {e}", status="err")

    # ---------- 函证状态（独立标签页） ----------
    def _build_status_tab(self):
        tab = self.tabview.tab("函证状态")
        body = ctk.CTkFrame(tab, fg_color="transparent")
        body.pack(fill="x", padx=16, pady=16)
        handler = "on_status_refresh"

        ctk.CTkLabel(body, text="函证状态管理", font=self.fh,
                     text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(body,
                     text="按平台「函证管理」筛选条件关联函证状态。每次刷新另存新文件"
                          "output/函证状态/函证状态_年月日_序号.xlsx，不覆盖已有结果；"
                          "不填筛选=全量刷新，填了筛选=只更新命中的行。",
                     font=self.fs, text_color=SUB, justify="left", anchor="w",
                     wraplength=780).pack(anchor="w", pady=(4, 0))

        # 六个筛选条件（对应平台函证管理上方筛选项，留空＝不限制）
        ctk.CTkLabel(body, text="筛选条件（可留空）：", font=self.fs,
                     text_color=SUB, anchor="w").pack(anchor="w", pady=(12, 4))
        self.status_filter_entries = {}
        # 「状态」用下拉框（平台状态是有限枚举，手打容易打错匹配不上）；
        # 其余字段用文本框。key 与 status_manager.refresh 的 filters 约定一致。
        fields = [("函证编号", "upstreamEventSerialNo"), ("项目名称", "projectName"),
                  ("银行名称", "bankName"), ("公司名称", "enterpriseName"),
                  ("提交人", "applicationorName"), ("状态", "statusName")]
        grid = ctk.CTkFrame(body, fg_color="transparent")
        grid.pack(anchor="w")
        for i, (label, key) in enumerate(fields):
            cell = ctk.CTkFrame(grid, fg_color="transparent")
            cell.grid(row=i // 3, column=i % 3, padx=(0, 12), pady=4, sticky="w")
            ctk.CTkLabel(cell, text=label, font=self.fxs, text_color=SUB,
                         anchor="w").pack(anchor="w")
            if key == "statusName":
                # 状态下拉：默认「不限」，选中具体状态才作为筛选
                status_values = [config.STATUS_ANY] + list(config.CONFIRM_STATUSES)
                e = ctk.CTkOptionMenu(
                    cell, values=status_values, width=200, height=28,
                    font=self.fs, fg_color=INPUT, button_color=ACC,
                    button_hover_color=ACC_H, text_color=TEXT,
                    dropdown_fg_color=SURF, dropdown_hover_color=ACC_H,
                    dropdown_text_color=TEXT, corner_radius=6)
                e.set(config.STATUS_ANY)
            else:
                e = ctk.CTkEntry(cell, width=200, height=28, font=self.fs, fg_color=INPUT,
                                 border_color=BORDER, corner_radius=6, text_color=TEXT,
                                 placeholder_text="可选")
            e.pack()
            self.status_filter_entries[key] = e

        # 刷新按钮
        btnrow = ctk.CTkFrame(body, fg_color="transparent")
        btnrow.pack(anchor="w", pady=(12, 0))
        self.run_buttons[handler] = self._button(
            btnrow, "刷新状态", command=lambda h=handler: getattr(self, h)(), kind="primary")
        self.run_buttons[handler].pack(side="left")
        ctk.CTkLabel(btnrow, text="  输出：output/函证状态/函证状态_日期_序号.xlsx（不覆盖）",
                     font=self.fxs, text_color=SUB).pack(side="left")

    # ---------- 删除待提交函证（独立标签页） ----------
    def _build_delete_tab(self):
        tab = self.tabview.tab("删除函证")
        body = ctk.CTkFrame(tab, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=10)

        ctk.CTkLabel(body, text="删除待提交函证", font=self.fh,
                     text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(body,
                     text="只删除「待提交(事务所)」状态的函证，已提交/其它状态自动跳过。"
                          "删除不可恢复，执行前会先给出清单确认。",
                     font=self.fs, text_color=SUB, justify="left",
                     anchor="w", wraplength=760).pack(anchor="w", pady=(2, 0))

        # 第一步：导出判断表
        ctk.CTkLabel(body, text="第一步：按项目导出待提交清单（Excel，含制作时录入的信息）",
                     font=self.fs, text_color=TEXT, anchor="w").pack(anchor="w", pady=(12, 2))
        row1 = ctk.CTkFrame(body, fg_color="transparent")
        row1.pack(anchor="w")
        ctk.CTkLabel(row1, text="项目名称", font=self.fxs, text_color=SUB).pack(side="left")
        self.del_project_entry = ctk.CTkEntry(
            row1, width=300, height=28, font=self.fs, fg_color=INPUT,
            border_color=BORDER, corner_radius=6, text_color=TEXT,
            placeholder_text="留空 = 全部待提交")
        self.del_project_entry.pack(side="left", padx=(6, 0))
        self.del_export_btn = self._button(row1, "导出待提交清单", self.on_del_export,
                                           kind="secondary")
        self.del_export_btn.pack(side="left", padx=(8, 0))

        # 第二步：打√后读回删除
        ctk.CTkLabel(body,
                     text="第二步：在导出表格最后一列「需要删除（打√）」给要删的行打 √ 并保存，"
                          "再点下面按钮选择这个表格。",
                     font=self.fs, text_color=TEXT, anchor="w", justify="left",
                     wraplength=760).pack(anchor="w", pady=(10, 2))
        row2 = ctk.CTkFrame(body, fg_color="transparent")
        row2.pack(anchor="w")
        self.del_pick_btn = self._button(row2, "选择判断表并删除", self.on_del_checklist_choose,
                                         kind="primary")
        self.del_pick_btn.pack(side="left")
        ctk.CTkLabel(row2, text="  导出目录：output/删除记录/", font=self.fxs,
                     text_color=SUB).pack(side="left")

        # 备选：直接粘贴编号
        ctk.CTkLabel(body, text="备选：直接粘贴函证编号（每行一个，也可用空格/逗号分隔）",
                     font=self.fs, text_color=TEXT, anchor="w").pack(anchor="w", pady=(12, 2))
        self.del_textbox = ctk.CTkTextbox(body, height=46, font=self.fs, fg_color=INPUT,
                                          border_color=BORDER, border_width=1, corner_radius=6,
                                          text_color=TEXT, wrap="none")
        self.del_textbox.pack(fill="x")
        row3 = ctk.CTkFrame(body, fg_color="transparent")
        row3.pack(anchor="w", pady=(8, 0))
        self.del_exec_btn = self._button(row3, "按编号预览并删除", self.on_delete_begin,
                                         kind="secondary")
        self.del_exec_btn.pack(side="left")

    def on_del_export(self):
        """按项目导出待提交判断表（后台线程）。"""
        project = self.del_project_entry.get().strip()
        self._set_enabled(self.del_export_btn, False)
        self._log(f"正在导出待提交清单（项目：{project or '全部'}）…")

        def _run():
            from core import bulk_delete
            try:
                path, n = bulk_delete.export_checklist(project=project)
            except Exception as e:
                self.ui_queue.put((self._on_del_exported,
                                   (None, None, f"{type(e).__name__}: {e}")))
                return
            self.ui_queue.put((self._on_del_exported, (path, n, None)))

        threading.Thread(target=_run, daemon=True).start()

    def _on_del_exported(self, path, n, err):
        self._set_enabled(self.del_export_btn, True)
        if err:
            self._log(f"导出待提交清单失败：{err}", status="err")
            messagebox.showerror("导出失败", err)
            return
        if not n:
            msg = "没有符合条件的「待提交(事务所)」函证。"
            self._log(msg, status="warn")
            messagebox.showinfo("导出结果", msg)
            return
        self._log(f"已导出 {n} 条待提交函证：{path}", status="ok")
        try:
            os.startfile(str(path))
        except Exception:
            pass
        messagebox.showinfo(
            "导出完成",
            f"已导出 {n} 条待提交函证：\n{path}\n\n"
            "请在最后一列「需要删除（打√）」给要删的行打 √，保存后回来点"
            "「选择判断表并删除」。")

    def on_del_checklist_choose(self):
        """选择打过 √ 的判断表 → 解析 → 校验 → 预览确认。"""
        from core import bulk_delete
        init_dir = bulk_delete.CHECK_OUT_DIR
        f = filedialog.askopenfilename(
            title="选择已打 √ 的判断表",
            initialdir=str(init_dir if init_dir.exists() else config.OUTPUT_DIR),
            filetypes=[("Excel 表格", "*.xlsx")])
        if not f:
            return
        try:
            parsed = bulk_delete.read_checklist(f)
        except Exception as e:
            self._log(f"读取判断表失败：{e}", status="err")
            messagebox.showerror("读取失败", str(e))
            return
        if parsed.get("error"):
            self._log(f"判断表读取失败：{parsed['error']}", status="err")
            messagebox.showerror("判断表有问题", parsed["error"])
            return
        if parsed.get("note"):
            self._log(parsed["note"], status="warn")
        serials = parsed.get("serials") or []
        if not serials:
            msg = (f"判断表共 {parsed['total']} 行，没有在「{parsed['check_col']}」"
                   "列打 √ 的行。")
            self._log(msg, status="warn")
            messagebox.showinfo("没有要删除的", msg)
            return
        self._log(f"判断表共 {parsed['total']} 行，打 √ {len(serials)} 行，开始校验当前状态…")
        self._set_enabled(self.del_pick_btn, False)
        self._run_del_preview(serials)

    def _run_del_preview(self, serials):
        def _run():
            from core import bulk_delete
            try:
                pv = bulk_delete.preview(serials)
            except Exception as e:
                self.ui_queue.put((self._on_del_preview,
                                   (None, f"{type(e).__name__}: {e}")))
                return
            self.ui_queue.put((self._on_del_preview, (pv, None)))

        threading.Thread(target=_run, daemon=True).start()

    @staticmethod
    def _del_row_text(r):
        return (f"{r.get('函证编号', '')}   {r.get('被审计企业', '')}   "
                f"{r.get('银行名称', '')}   {r.get('制作时间', '')}")

    def on_delete_begin(self):
        """备选：粘贴编号 → 校验 → 预览确认。"""
        from core import bulk_delete
        try:
            serials = bulk_delete.parse_serials(self.del_textbox.get("1.0", "end"))
        except Exception:
            serials = []
        if not serials:
            messagebox.showinfo("删除待提交函证", "没有待删除的编号。请粘贴函证编号后重试。")
            return
        self._set_enabled(self.del_exec_btn, False)
        self._log(f"正在校验 {len(serials)} 个编号的当前状态…")
        self._run_del_preview(serials)

    def _on_del_preview(self, pv, err):
        if err:
            self._set_enabled(self.del_exec_btn, True)
            self._set_enabled(self.del_pick_btn, True)
            self._log(f"校验待删清单失败：{err}", status="err")
            messagebox.showerror("校验失败", err)
            return
        to_delete, skipped = pv["to_delete"], pv["skipped"]
        if not to_delete:
            self._set_enabled(self.del_exec_btn, True)
            self._set_enabled(self.del_pick_btn, True)
            msg = ("这些编号都不在待提交清单里（可能已提交、已删除或编号有误），"
                   "没有可删的函证。")
            self._log(msg, status="warn")
            messagebox.showinfo("无可删除", msg)
            return
        lines = [self._del_row_text(r) for r in to_delete[:15]]
        if len(to_delete) > 15:
            lines.append(f"…… 还有 {len(to_delete) - 15} 条（完整清单见导出结果）")
        msg = (f"即将删除 {len(to_delete)} 条待提交函证（删除后不可恢复）：\n\n"
               + "\n".join(lines))
        if skipped:
            msg += f"\n\n有 {len(skipped)} 个编号不在待提交清单，将跳过、不会调用删除。"
        msg += "\n\n确认删除？"
        if not messagebox.askyesno("确认删除待提交函证", msg, icon="warning", default="no"):
            self._set_enabled(self.del_exec_btn, True)
            self._set_enabled(self.del_pick_btn, True)
            self._log("已取消删除", status="warn")
            return
        targets = [r["函证编号"] for r in to_delete]
        self._log(f"开始删除 {len(targets)} 条待提交函证…")
        threading.Thread(target=self._del_worker, args=(targets,), daemon=True).start()

    def _del_worker(self, serials):
        from core import bulk_delete
        try:
            results = bulk_delete.delete_many(
                serials,
                progress=lambda i, total, rec: self._log(
                    f"[删除] {i}/{total} {rec.get('函证编号', '')} {rec.get('结果', '')}"
                    + (f"，{rec.get('说明')}" if rec.get("说明") else "")),
                log=lambda m: self._log(f"[删除] {m}"))
            path = bulk_delete.export_results(results)
            self.ui_queue.put((self._on_del_done, (results, path)))
        except Exception as e:
            self._log(f"删除异常：{type(e).__name__}: {e}", status="err")
            self.ui_queue.put((self._on_del_done, (None, None)))

    def _on_del_done(self, results, path):
        self._set_enabled(self.del_exec_btn, True)
        self._set_enabled(self.del_pick_btn, True)
        if not results:
            messagebox.showerror("删除失败", "删除过程异常，详情见日志。")
            return
        ok = sum(1 for r in results if r.get("结果") == "已删除")
        skip = sum(1 for r in results if r.get("结果") == "跳过")
        fail = len(results) - ok - skip
        self._log(f"删除完成：成功 {ok} 条，跳过 {skip} 条，失败 {fail} 条", status="ok")
        extra = ""
        if path:
            extra = f"\n\n结果已导出：\n{path}"
            self._log(f"删除结果已导出：{path}")
        messagebox.showinfo("删除完成",
                            f"成功删除 {ok} 条，跳过 {skip} 条，失败 {fail} 条。{extra}")

    # ---------- 打开模板文件夹 ----------
    def _build_open_folder_row(self, tab):
        row = ctk.CTkFrame(tab, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(0, 12))
        # 刷新模板列表按钮：向 templates/ 文件夹新增/删除模板后，无需重启即可刷新下拉框
        self._button(row, "↻", self._refresh_template_menus,
                     kind="secondary", width=34).pack(side="right", padx=(6, 0))
        self._button(row, "templates", self.on_open_template_folder,
                     kind="secondary").pack(side="right")

    # ---------- 函证解密标签页（上部：批量下载+自动解密；下部：单独解密） ----------
    def _build_encdec_tab(self):
        tab = self.tabview.tab("函证解密")

        # 上部：批量下载（含自动解密）——复用 _build_tab 的模板/方式/按钮机制
        self._build_tab(tab, DOWNLOAD_FN)

        # 下部：单独批量解密（不受下载影响，可独立使用）
        body = ctk.CTkFrame(tab, fg_color="transparent")
        body.pack(fill="x", padx=16, pady=16)
        ctk.CTkLabel(body, text="函证解密", font=self.fh,
                     text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(body,
                     text="内置国密（SM2/SM4/SM3）解密引擎，批量自动化解密平台加密包。",
                     font=self.fs, text_color=SUB, justify="left", anchor="w",
                     wraplength=760).pack(anchor="w", pady=(4, 0))
        self._build_encdec_batch(body)

    def _build_encdec_batch(self, body):
        """批量自动化解密区块。"""
        ctk.CTkLabel(body, text="批量自动化解密", font=self.fb,
                     text_color=TEXT, anchor="w").pack(anchor="w")
        ctk.CTkLabel(body,
                     text="选择平台下载的加密包（.zip，内含 scode.txt 与加密文件），"
                          "用本机构私钥（privateKey.pri）自动完成 SM2 解密钥 + SM4 解密文件，"
                          "支持一次选择多个、连续解密，结果按包归档到解密产物目录。",
                     font=self.fs, text_color=SUB, justify="left", anchor="w",
                     wraplength=760).pack(anchor="w", pady=(4, 0))

        # 已选加密包列表
        self.encdec_zip_label = ctk.CTkLabel(body, text="待解密包：未选择",
                                             font=self.fs, text_color=SUB, anchor="w")
        self.encdec_zip_label.pack(anchor="w", pady=(10, 0))

        row2 = ctk.CTkFrame(body, fg_color="transparent")
        row2.pack(anchor="w", pady=(10, 0))
        self._button(row2, "选择加密包（可多选）", self.on_encdec_select_zips,
                     kind="primary").pack(side="left")
        self._button(row2, "开始批量解密", self.on_encdec_batch_run,
                     kind="primary").pack(side="left", padx=(8, 0))
        self._button(row2, "打开解密产物目录", self.on_encdec_open_decrypt,
                     kind="secondary").pack(side="left", padx=(8, 0))

        # 私钥状态提示
        pri_ok = config.ENCDEC_PRIKEY.exists()
        self.encdec_prikey_label = ctk.CTkLabel(
            body,
            text=("私钥就绪：privateKey.pri" if pri_ok
                  else "⚠ 未找到 privateKey.pri，批量解密不可用"),
            font=self.fxs,
            text_color=(SUB if pri_ok else "#B00020"),
            anchor="w")
        self.encdec_prikey_label.pack(anchor="w", pady=(8, 0))

        self.encdec_zips = []  # 待解密的 zip 路径列表

    def on_encdec_select_zips(self):
        """选择多个加密包（.zip）。"""
        paths = filedialog.askopenfilenames(
            title="选择平台下载的加密包（可多选）",
            filetypes=[("加密包", "*.zip"), ("所有文件", "*.*")])
        if paths:
            self.encdec_zips = list(paths)
            self.encdec_zip_label.configure(
                text=f"待解密包：{len(self.encdec_zips)} 个")
            for p in self.encdec_zips:
                self._log(f"[批量解密] 已选择：{Path(p).name}")

    def on_encdec_batch_run(self):
        """执行批量自动化解密（后台线程）。"""
        if not self.encdec_zips:
            self._log("请先选择要解密的加密包", status="warn")
            return
        if not config.ENCDEC_PRIKEY.exists():
            self._log("未找到 privateKey.pri，无法解密。请确认私钥文件已随程序部署",
                      status="err")
            messagebox.showerror("缺少私钥", f"未找到私钥文件：\n{config.ENCDEC_PRIKEY}")
            return

        zips = list(self.encdec_zips)
        self._log(f"[批量解密] 开始解密 {len(zips)} 个加密包...")

        def _run():
            from core import encdec
            ok = fail = 0
            for i, zp in enumerate(zips, 1):
                r = encdec.decrypt_package(zp)
                if r["ok"]:
                    ok += 1
                    self._log(f"[批量解密] ({i}/{len(zips)}) {r['zip']} 成功 → {r['out_dir']}",
                              status="ok")
                else:
                    fail += 1
                    self._log(f"[批量解密] ({i}/{len(zips)}) {r['zip']} 失败：{r['error']}",
                              status="err")
            self._log(f"[批量解密] 完成：成功 {ok} 个，失败 {fail} 个",
                      status="ok" if fail == 0 else "warn")
            self.encdec_zips = []

        threading.Thread(target=_run, daemon=True).start()

    def on_encdec_open_decrypt(self):
        try:
            import os
            config.ENCDEC_DECRYPT_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(str(config.ENCDEC_DECRYPT_DIR))
        except Exception as e:
            self._log(f"打开解密产物目录失败：{e}", status="err")


def main():
    root = ctk.CTk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()