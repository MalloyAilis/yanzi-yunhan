# -*- coding: utf-8 -*-
"""雁字云函 入口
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


def _record_install_dir():
    """记录安装目录，供「设置 → 软件更新」静默升级时回传 /DIR=。
    否则用户当初装到 D 盘的，升级会落到 Program Files 变成两份。"""
    try:
        from core import config
        config.record_install_dir()
    except Exception:
        pass


_record_install_dir()


def _report_startup_error(log_path, exc_text):
    """把启动期异常写入日志 + 弹窗（pythonw 无控制台，必须弹窗才能被看见）。"""
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write("\n" + "=" * 60 + "\n")
            f.write(exc_text)
    except Exception:
        pass
    try:
        ctypes.windll.user32.MessageBoxW(
            0, f"程序启动失败，详情已写入：\n{log_path}",
            "雁字云函 - 启动错误", 0x10)  # 0x10 = 错误图标
    except Exception:
        pass


if __name__ == "__main__":
    import traceback
    from pathlib import Path
    log_path = Path(__file__).resolve().parent / "启动错误.log"
    try:
        from gui.app import main
        main()
    except SystemExit:
        raise
    except BaseException:
        _report_startup_error(log_path, traceback.format_exc())
        raise