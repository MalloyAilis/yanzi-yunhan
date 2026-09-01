# -*- coding: utf-8 -*-
"""回函情况查询
设计文档: docs/ARCHITECTURE.md 板块八（回函查询）
职责: 函证管理页按状态筛选抓列表数据导出 Excel。
注意: 当前只抓当前页(未翻页), 若平台分页需扩展(参考 downloader 的翻页工具)。
"""
import time
from datetime import datetime
from core import config, browser, excel_io


def _click(page, text):
    """鲁棒按钮点击（兼容非button标签）"""
    try:
        page.keyboard.press("Escape")
        time.sleep(0.3)
        locs = page.locator(f"text='{text}'")
        n = locs.count()
        for i in range(n):
            try:
                loc = locs.nth(i)
                if loc.is_visible(timeout=1000):
                    loc.click()
                    return True
            except Exception:
                continue
    except Exception:
        pass
    return False


def query_reply(page, status: str = "已回函") -> list:
    """函证管理页按状态筛选，抓取列表数据"""
    browser.goto(page, config.SITE + "#/confirm/list", wait=5)
    sel = page.locator(".el-select").first
    if sel.count() > 0:
        sel.click(); time.sleep(1)
        item = page.locator(f".el-select-dropdown__item:text('{status}')").first
        if item.count() > 0 and item.is_visible(timeout=3000):
            item.click(); time.sleep(1)
    _click(page, "查询")
    time.sleep(4)
    browser.dismiss_dialog(page)
    rows = []
    try:
        trs = page.eval_on_selector_all(
            ".el-table__body-wrapper tbody tr",
            "els => els.map(e => Array.from(e.children).map(td => td.innerText.trim()))")
        for tr in trs:
            if tr and any(tr):
                rows.append(tr)
    except Exception:
        pass
    return rows


def query_to_excel(page, statuses=("待回函", "已回函")) -> str:
    all_rows = []
    for st in statuses:
        try:
            rows = query_reply(page, st)
            for r in rows:
                all_rows.append({"状态": st, "行": " | ".join(str(x) for x in r)})
        except Exception as e:
            all_rows.append({"状态": st, "行": f"错误: {e}"})
    out = config.OUTPUT_DIR / f"回函情况_{datetime.now():%Y%m%d_%H%M%S}.xlsx"
    excel_io.write_result(out, ["状态", "行"], all_rows)
    return str(out)