# -*- coding: utf-8 -*-
"""Auto Bank-Confirmation 入口
设计文档: docs/ARCHITECTURE.md 板块一（入口与启动）
职责: DPI 声明(必须在建窗前) + 启动 GUI。修改入口逻辑见该文档。
"""
import ctypes
import sys


def _set_dpi_aware():
    """声明 DPI awareness：避免 Windows 位图拉伸导致窗口/图标模糊。
    必须在创建任何窗口之前调用。"""
    if sys.platform != "win32":
        return
    try:
        # 2 = per-monitor DPI aware（最佳）；失败则回退 system aware(1)
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


_set_dpi_aware()

from gui.app import main

if __name__ == "__main__":
    main()