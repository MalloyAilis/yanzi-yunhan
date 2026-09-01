# -*- coding: utf-8 -*-
"""批量发函：单个函证制作(保存草稿) + 批量制函(一窗口多函证)
设计文档: docs/ARCHITECTURE.md 板块六(逐条制函) / 板块七(批量制函)
职责: 平台制函表单的自动化填充。确定版机制见下注释; 批量制函走 ID 定位
     (confirmArray.{i}.{field}), 单窗口上限20张(分批), 只点「保存」不提交。
确定版机制(逐步骤录制确认):
- 项目名称/银行名称: 普通下拉(点输入框->点LI选项, 不输入过滤)
- 被审计企业: 表格模态(搜索->查询->点行radio->弹窗内确定)
- 银行账号: 文本输入
- 联行号/省/市: 选银行后自动带出
- 询证日期: 日历选择(审计年度区间)
- 下一步->弹窗确定->保存->返回
"""
import logging
import time
from datetime import datetime
from core import config, browser, excel_io

log = logging.getLogger("dispatcher")


def _wait_for(page, locator, timeout=5.0):
    """条件等待元素出现（替代固定 sleep，更快且稳定）：
    元素在 timeout 内出现则立即返回 True，超时返回 False。"""
    try:
        loc = page.locator(locator).first
        loc.wait_for(state="visible", timeout=timeout * 1000)
        return True
    except Exception:
        return False


def _short_wait(seconds=0.3):
    """短等待：仅用于点击后极短的必要间隔，不再用于等待页面加载"""
    time.sleep(seconds)


def _fill_text(page, placeholder, value):
    """按 placeholder 填充文本输入框（只读跳过）"""
    if value is None or str(value).strip() == "":
        return
    try:
        loc = page.locator(f"input[placeholder*='{placeholder}'],textarea[placeholder*='{placeholder}']").first
        if loc.count() == 0:
            return
        if loc.get_attribute("readonly") is not None:
            return
        loc.fill(str(value))
        time.sleep(0.3)
    except Exception as e:
        log.warning("字段[%s]失败: %s", placeholder, e)


def _fill_label(page, label, value):
    """按表单label填充（placeholder为空）；只读跳过"""
    if value is None or str(value).strip() == "":
        return
    try:
        item = page.locator(".el-form-item", has_text=label).first
        inp = item.locator("input,textarea").first
        if inp.count() > 0 and inp.is_visible(timeout=1500):
            if inp.get_attribute("readonly") is not None:
                return
            inp.fill(str(value))
            time.sleep(0.3)
    except Exception as e:
        log.warning("字段[%s]失败: %s", label, e)


def _select(page, placeholder, value):
    """普通/可过滤下拉：点输入框 -> 直点选项; 找不到则输入过滤后点"""
    if value is None or str(value).strip() == "":
        return
    try:
        inp = page.locator(f"input[placeholder*='{placeholder}']").first
        inp.click()
        # 条件等待下拉出现（替代固定 sleep）
        if not _wait_for(page, ".el-select-dropdown__item", timeout=3):
            log.warning("下拉[%s]未弹出选项", placeholder)
        items = page.locator(".el-select-dropdown__item")
        n = items.count()
        # 1) 直点匹配项
        for i in range(n):
            t = _safe_text(items.nth(i))
            if t == str(value):
                items.nth(i).click()
                time.sleep(0.8)
                return
        # 2) 输入过滤后再点
        try:
            if inp.get_attribute("readonly") is None:
                inp.fill(str(value))
                _wait_for(page, ".el-select-dropdown__item", timeout=2)
                for i in range(items.count()):
                    t = _safe_text(items.nth(i))
                    if t == str(value):
                        items.nth(i).click()
                        time.sleep(0.8)
                        return
        except Exception:
            pass
        # 3) 失败诊断
        opts = [_safe_text(items.nth(i)) for i in range(min(items.count(), 30))]
        log.warning("下拉[%s]未找到[%s]; 选项前30: %s", placeholder, value, opts)
        page.keyboard.press("Escape")
    except Exception as e:
        log.warning("下拉[%s]异常: %s", placeholder, e)


def _safe_text(loc):
    try:
        return (loc.inner_text() or "").strip()
    except Exception:
        return ""


def _click_in_visible_dialog(page, text):
    """在可见弹窗/面板内点击文本按钮（含 el-picker-panel 日期面板）"""
    try:
        for sel in (".el-dialog", ".el-drawer", ".el-picker-panel"):
            dlg = page.locator(f"{sel}:visible").first
            if dlg.count() > 0:
                btn = dlg.locator(f"text='{text}'").first
                if btn.count() > 0 and btn.is_visible(timeout=1500):
                    btn.click()
                    return True
    except Exception:
        pass
    return False


def _dismiss_rules_dialog(page):
    """精确关闭「银行业务规则」弹窗: 只在可见弹窗内部点它的按钮, 不碰表单"""
    for _ in range(6):
        try:
            dlg = page.locator(".el-dialog:visible").first
            if dlg.count() == 0:
                return
            txt = dlg.inner_text()
            if "规则" not in txt and "规则" not in txt.replace(" ", ""):
                return  # 不是规则弹窗, 不动
            for bt in ("已阅读并同意", "下一步", "关闭"):
                b = dlg.locator(f"text='{bt}'").first
                if b.count() > 0 and b.is_visible(timeout=1000):
                    b.click()
                    time.sleep(1.5)
                    break
            else:
                return
        except Exception:
            break


def _select_company(page, name):
    """被审计企业：表格模态（点输入框→弹窗搜索→查询→点行radio→弹窗内确定）"""
    if name is None or str(name).strip() == "":
        return
    try:
        inp = page.locator("input[placeholder*='请选择被审计企业']").first
        inp.click()
        time.sleep(1.5)
        dlg = page.locator(".el-dialog:visible").first
        if dlg.count() == 0:
            log.warning("被审计企业弹窗未打开")
            return
        # 搜索
        search = dlg.locator("input[placeholder*='企业名称']").first
        if search.count() > 0 and search.is_visible(timeout=2500):
            search.fill(str(name))
            time.sleep(1)
            q = dlg.locator("text='查询'").first
            if q.count() > 0 and q.is_visible(timeout=1500):
                q.click()
                time.sleep(1.5)
        # 点匹配行(radio标签, 而非隐藏input)
        row = dlg.locator(f"tr:has-text('{name}')").first
        if row.count() > 0 and row.is_visible(timeout=2000):
            radio = row.locator(".el-radio").first
            if radio.count() > 0 and radio.is_visible(timeout=1500):
                radio.click()
            else:
                row.click()
            time.sleep(1)
        else:
            log.warning("被审计企业未找到行: %s", name)
        # 弹窗内确定
        _click_in_visible_dialog(page, "确定")
        time.sleep(1.5)
        cur = inp.input_value()
        if cur and cur != str(name):
            log.warning("被审计企业值不符: 期望=%s 实际=%s", name, cur)
    except Exception as e:
        log.warning("被审计企业选择异常: %s", e)


def _pick_date(page, placeholder, ymd: str) -> bool:
    """日期选择: 直接输入或日历; 返回是否成功"""
    if not ymd:
        return True  # 空值视为无需填
    try:
        y, m, d = (int(x) for x in ymd.split("-"))
    except Exception:
        return True
    try:
        inp = page.locator(f"input[placeholder*='{placeholder}']").first
        if inp.count() == 0:
            log.warning("日期输入框[%s]不存在", placeholder)
            return False
        inp.click()  # 自动滚动到可见
        time.sleep(1.2)
        # 直接输入
        try:
            if inp.get_attribute("readonly") is None:
                inp.fill(f"{y:04d}-{m:02d}-{d:02d}")
                page.keyboard.press("Enter")
                time.sleep(0.6)
                return True
        except Exception:
            pass
        # 日历导航: 年份->月份->日
        try:
            lbl = page.locator(".el-date-picker__header-label").first
            lbl.click(); time.sleep(0.8)
            cell = page.locator(f".el-year-table td:has-text('{y}')").first
            if cell.count() > 0:
                cell.click(); time.sleep(0.8)
        except Exception:
            pass
        try:
            lbl = page.locator(".el-date-picker__header-label").nth(1)
            lbl.click(); time.sleep(0.8)
            cell = page.locator(f".el-month-table td:has-text('{m} 月')").first
            if cell.count() > 0:
                cell.click(); time.sleep(0.8)
        except Exception:
            pass
        try:
            cell = page.locator(f".el-date-table td.available:has-text('{d}')").first
            if cell.count() > 0:
                cell.click(); time.sleep(0.6)
        except Exception:
            pass
        # 关闭面板
        if _click_in_visible_dialog(page, "确定"):
            time.sleep(0.5)
        else:
            try:
                now_btn = page.locator("text='此刻'").first
                if now_btn.count() > 0 and now_btn.is_visible(timeout=1000):
                    now_btn.click(); time.sleep(0.5)
                    _click_in_visible_dialog(page, "确定")
                    time.sleep(0.5)
                else:
                    page.keyboard.press("Escape")
            except Exception:
                page.keyboard.press("Escape")
        # 验证是否有值
        try:
            v = inp.input_value()
            if v.strip():
                return True
        except Exception:
            pass
        log.warning("日期[%s]选择后无值", placeholder)
        return False
    except Exception as e:
        log.warning("日期[%s]异常: %s", placeholder, e)
        return False


def _ensure_template(page, template="格式二"):
    try:
        r = page.locator(f"label.el-radio:has-text('{template}')").first
        if r.count() > 0 and not r.locator("input[type=radio]").is_checked():
            r.click()
            time.sleep(0.5)
    except Exception:
        pass


def _click_button(page, text, timeout=15000):
    """通用文本按钮点击（不预先按Escape）"""
    try:
        locs = page.locator(f"text='{text}'")
        n = locs.count()
        for i in range(n):
            try:
                loc = locs.nth(i)
                if loc.is_visible(timeout=1200):
                    loc.click(timeout=timeout)
                    return True
            except Exception:
                continue
    except Exception:
        pass
    return False


def _verify_fields(page, row: dict) -> list:
    """回读验证字段, 返回检查结果"""
    checks = []
    try:
        for label, ph in [("项目名称", "请选择项目名称"), ("被审计企业", "请选择被审计企业"),
                          ("银行名称", "请选择银行名称"), ("银行账号", None),
                          ("银行所在省", "省"), ("银行所在市", "市")]:
            try:
                inp = page.locator(f"input[placeholder*='{ph}']").first if ph else \
                    page.locator(".el-form-item", has_text=label).first.locator("input").first
                v = inp.input_value()
                expected = str(row.get(label, "")).strip()
                ok = str(v).strip() == expected
                checks.append(f"{label}={'OK' if ok else f'FAIL({v}|期望{expected})'}")
            except Exception as e:
                checks.append(f"{label}=读取失败({type(e).__name__})")
    except Exception:
        pass
    return checks


def _dump_buttons(page):
    try:
        return page.eval_on_selector_all(
            "button,.el-button,a[class*='btn']",
            "els => els.map(e => e.tagName + ':' + JSON.stringify(e.innerText.trim()))")
    except Exception:
        return []


def dispatch_single(page, row: dict, interval: float = 1.0) -> dict:
    """逐条制函：基础信息→下一步→确定→保存→返回"""
    result = {"银行账号": row.get("银行账号", ""), "状态": "失败", "失败原因": ""}
    try:
        browser.goto(page, config.SITE + "#/confirm/list", wait=4)
        if not _click_button(page, "函证制作"):
            result["失败原因"] = f"未找到函证制作; 按钮={_dump_buttons(page)[:10]}"
            return result
        # 条件等待制函表单出现（替代固定 sleep）
        _wait_for(page, "input[placeholder*='请选择项目名称']", timeout=5)
        _dismiss_rules_dialog(page)
        time.sleep(1)

        # ==== 基础信息 ====
        _select(page, "请选择项目名称", row.get("项目名称"))
        _select_company(page, row.get("被审计企业"))
        _select(page, "请选择银行名称", row.get("银行名称"))
        # 联行号/省/市: 选银行后自动带出; 若清单提供则覆盖
        # 注意: 省/市是联动普通下拉(市依赖省), 先省后市
        _fill_text(page, "请输入银行联行号", row.get("银行联行号"))
        _select(page, "省", row.get("银行所在省"))
        time.sleep(1)
        _select(page, "市", row.get("银行所在市"))
        _fill_label(page, "银行账号", row.get("银行账号"))
        _fill_text(page, "请输入开户行名称", row.get("开户行名称"))
        _fill_text(page, "请输入详细地址", row.get("银行详细地址"))  # 必填
        _fill_text(page, "请输入内部备注", row.get("内部备注"))
        _ensure_template(page, "格式二")
        # 询证日期必填
        if not (_pick_date(page, "开始日期", row.get("询证开始日期")) and _pick_date(page, "结束日期", row.get("询证结束日期"))):
            result["失败原因"] = "询证日期未成功填写(必填)"
            return result
        checks = _verify_fields(page, row)
        result["字段验证"] = checks
        if any("FAIL" in c for c in checks):
            log.warning("字段验证有FAIL: %s", checks)

        # ==== 下一步/下一页 -> 弹窗确定 ====
        if not (_click_button(page, "下一步") or _click_button(page, "下一页")):
            result["失败原因"] = f"未找到下一步/下一页; 按钮={_dump_buttons(page)[:14]}"
            return result
        # 条件等待下一页/弹窗出现（替代固定 sleep）
        _wait_for(page, "text=保存", timeout=4)
        if not _click_in_visible_dialog(page, "确定"):
            _click_button(page, "确定") or _click_button(page, "确 定")
        _wait_for(page, ".el-dialog, .el-form-item", timeout=3)  # 等下一页渲染

        # ==== 保存(不提交): 下一页底部 ====
        page.mouse.wheel(0, 1500)
        time.sleep(1)
        if not _click_button(page, "保存"):
            # 若已出现「再制作一笔」说明已保存成功
            try:
                if page.locator("text=再制作一笔").first.is_visible(timeout=1500):
                    result["状态"] = "成功"
                    time.sleep(interval)
                    return result
            except Exception:
                pass
            result["失败原因"] = f"未找到保存按钮; 按钮={_dump_buttons(page)}"
            return result
        _wait_for(page, ".el-dialog:visible", timeout=3)  # 等保存确认弹窗
        _click_in_visible_dialog(page, "确定") or _click_button(page, "确定") or _click_button(page, "确 定")
        time.sleep(1)

        # ==== 验证错误提示 + 返回 ====
        err = ""
        try:
            el = page.locator(".el-message--error").first
            if el.count() > 0 and el.is_visible(timeout=1200):
                err = el.inner_text().strip()[:100]
        except Exception:
            pass
        if err:
            result["失败原因"] = f"平台拒绝: {err}"
            return result
        _click_button(page, "返回")
        time.sleep(1.5)
        result["状态"] = "成功"
        time.sleep(interval)
    except Exception as e:
        result["失败原因"] = f"{type(e).__name__}: {e}"
    return result


def dispatch_batch(page, rows, interval=1.0, progress=None) -> list:
    results = []
    for i, row in enumerate(rows, 1):
        r = dispatch_single(page, row, interval)
        results.append(r)
        if progress:
            progress(i, len(rows), r)
    out = config.OUTPUT_DIR / f"发函结果_{datetime.now():%Y%m%d_%H%M%S}.xlsx"
    excel_io.write_result(out, ["银行账号", "状态", "失败原因"], results)
    return results


def dispatch_batch_import(page, excel_path) -> dict:
    """路线A：批量制函 Excel 导入"""
    result = {"状态": "失败", "失败原因": ""}
    try:
        browser.goto(page, config.SITE + "#/confirm/list", wait=4)
        if not _click_button(page, "批量制函"):
            result["失败原因"] = "未找到批量制函入口"
            return result
        time.sleep(2)
        if not (_click_in_visible_dialog(page, "确定") or _click_button(page, "确 定") or _click_button(page, "确定")):
            result["失败原因"] = "未找到批量制函说明确认"
            return result
        time.sleep(3)
        fi = page.locator("input[type=file]").first
        if fi.count() > 0:
            fi.set_input_files(str(excel_path))
            time.sleep(3)
        else:
            result["失败原因"] = "未找到文件上传控件"
            return result
        if not _click_button(page, "保存"):
            result["失败原因"] = f"未找到保存按钮; 按钮={_dump_buttons(page)[:12]}"
            return result
        time.sleep(3)
        _click_in_visible_dialog(page, "确定") or _click_button(page, "确定") or _click_button(page, "确 定")
        _click_button(page, "返回")
        result["状态"] = "成功"
    except Exception as e:
        result["失败原因"] = f"{type(e).__name__}: {e}"
    return result


# ============ 批量制函（一窗口多函证, #/confirm/batchMake） ============
# 公共区字段 id（每批次一次）
BM_COMMON_IDS = {
    "回函地址": "feelbackAddress",
    "回函联系人": "feelbackContacts",
    "回函电话": "feelbackPhone",
    "回函电子邮箱": "feelbackEmail",
    "回函传真": "feelbackFax",
    "回函邮编": "feelbackPostcode",
    "会计师事务所经办人姓名": "operator",
    "会计师事务所经办人职务": "operatorDuties",
    "会计师事务所经办人电话": "operatorPhone",
}
# 卡片字段 id（confirmArray.{n}.{field}）
BM_CARD_IDS = {
    "项目名称": "projectId",        # 下拉
    "被审计企业": "enterpriseName",  # 弹窗
    "银行账号": "confirmationAccount",
    "银行名称": "bankName",          # 下拉
    "银行联行号": "cnaps",
    "开户行名称": "openBank",
    "银行所在省": "addressProvince",  # 下拉
    "银行所在市": "addressCity",      # 下拉
    "银行详细地址": "addressDetail",
    "询证基准日": "confirmDate",     # 日期
}


def _js_click_text(page, text):
    """JS 点击第一个可见文本==text 的元素"""
    try:
        return page.evaluate("""(text) => {
            const btns = [...document.querySelectorAll('button,span,a,[class*=btn],[class*=button],[class*=opera]')];
            const target = btns.filter(b => b.offsetParent !== null && b.innerText.trim() === text);
            if (target.length > 0) { target[0].click(); return true; }
            return false;
        }""", text)
    except Exception:
        return False


def _bm_click_select(page, card_idx, field, value, retries=3, force=False):
    """批量制函卡片下拉(id定位): 点输入框->点匹配选项
    选项只取「可见」dropdown 的 item（Element UI 关闭的下拉 display:none 残留于 body，
    避免混入其他卡片/已关闭下拉的旧选项）。
    改进(2026-08-19): 当前值已匹配则跳过(避免重复选择触发联动重置);
    点击后轮询等待目标选项出现(省/市联动异步加载; 不用 _wait_for 全局匹配,
    避免其他下拉残留导致提前返回时目标选项尚未加载); 精确匹配失败时包含匹配
    (平台选项可能带后缀, 如"贵阳市市辖区" vs 模板"贵阳市"); 找不到时重试。
    返回 True=已选上/值已匹配, False=失败。force=True 时忽略当前值匹配(强制重选, 用于触发联动)。"""
    if value is None or str(value).strip() == "":
        return True
    target = str(value).strip()
    try:
        inp = page.locator(f"#confirmArray\\.{card_idx}\\.{field}").first
        if inp.count() == 0:
            log.warning("批量制函下拉字段[id]不存在: confirmArray.%s.%s", card_idx, field)
            return False
        # 当前值已匹配 → 跳过（避免重复选择触发联动重置/清空联动值）
        if not force:
            try:
                if inp.input_value().strip() == target:
                    return True
            except Exception:
                pass
        for attempt in range(retries):
            # 下拉未展开时才点击(选省后联动可能已自动展开市下拉, 此时再点 input
            # 会被展开态的 caret 箭头图标拦截导致 click 超时; force 绕过拦截检查)
            items = page.locator(".el-select-dropdown:visible .el-select-dropdown__item")
            if items.count() == 0:
                try:
                    inp.click(force=True)
                except Exception as e:
                    log.warning("批量制函下拉[%s.%s]点击异常: %s", card_idx, field, e)
            # 轮询等待目标选项出现（联动加载可能较慢; 避免 _wait_for 匹配到其他下拉残留提前返回）
            deadline = time.time() + 5
            while time.time() < deadline:
                items = page.locator(".el-select-dropdown:visible .el-select-dropdown__item")
                n = items.count()
                # 1) 精确匹配
                for i in range(n):
                    t = _safe_text(items.nth(i))
                    if t == target:
                        items.nth(i).click()
                        time.sleep(0.8)
                        return True
                # 2) 包含匹配（平台选项可能带后缀，如"贵阳市市辖区" vs 模板"贵阳市"）
                for i in range(n):
                    t = _safe_text(items.nth(i))
                    if t and (target in t or t in target):
                        items.nth(i).click()
                        time.sleep(0.8)
                        return True
                time.sleep(0.3)
            opts = [_safe_text(items.nth(i)) for i in range(min(n, 20))]
            log.warning("批量制函下拉[%s.%s]第%d次未找到[%s]; 选项: %s",
                        card_idx, field, attempt + 1, target, opts)
            page.keyboard.press("Escape")
            time.sleep(1.5)  # 等待联动选项重新加载后重试
        log.warning("批量制函下拉[%s.%s]重试%d次仍失败", card_idx, field, retries)
        return False
    except Exception as e:
        log.warning("批量制函下拉[%s.%s]异常: %s", card_idx, field, e)
        return False


def _bm_fill_input(page, card_idx, field, value):
    """批量制函卡片文本框(id定位)填充"""
    if value is None or str(value).strip() == "":
        return
    try:
        loc = page.locator(f"#confirmArray\\.{card_idx}\\.{field}").first
        if loc.count() == 0:
            log.warning("批量制函字段[id]不存在: confirmArray.%s.%s", card_idx, field)
            return
        if loc.get_attribute("readonly") is not None:
            log.warning("批量制函字段只读: confirmArray.%s.%s", card_idx, field)
            return
        loc.fill(str(value))
        time.sleep(0.3)
    except Exception as e:
        log.warning("批量制函填充[%s.%s]异常: %s", card_idx, field, e)


def _bm_select_company(page, card_idx, name):
    """批量制函被审计企业(id定位): 点输入框->弹窗搜索选择"""
    if name is None or str(name).strip() == "":
        return
    try:
        inp = page.locator(f"#confirmArray\\.{card_idx}\\.enterpriseName").first
        inp.click()
        time.sleep(1.5)
        dlg = page.locator(".el-dialog:visible").first
        if dlg.count() == 0:
            log.warning("批量制函被审计企业弹窗未打开")
            return
        search = dlg.locator("input[placeholder*='企业名称']").first
        if search.count() > 0 and search.is_visible(timeout=2500):
            search.fill(str(name))
            time.sleep(1)
            q = dlg.locator("text='查询'").first
            if q.count() > 0 and q.is_visible(timeout=1500):
                q.click()
                time.sleep(1.5)
        row = dlg.locator(f"tr:has-text('{name}')").first
        if row.count() > 0 and row.is_visible(timeout=2000):
            radio = row.locator(".el-radio").first
            if radio.count() > 0 and radio.is_visible(timeout=1500):
                radio.click()
            else:
                row.click()
            time.sleep(1)
        _click_in_visible_dialog(page, "确定")
        time.sleep(1.5)
    except Exception as e:
        log.warning("批量制函被审计企业[%s]异常: %s", name, e)


def _bm_pick_date(page, card_idx, ymd):
    """批量制函询证基准日(id定位): 直接输入或日历"""
    if not ymd:
        return
    try:
        inp = page.locator(f"#confirmArray\\.{card_idx}\\.confirmDate").first
        if inp.count() == 0:
            return
        inp.click()
        time.sleep(1.2)
        try:
            if inp.get_attribute("readonly") is None:
                inp.fill(str(ymd))
                page.keyboard.press("Enter")
                time.sleep(0.6)
                return
        except Exception:
            pass
        _pick_date(page, "请选择询证基准日", ymd)
    except Exception as e:
        log.warning("批量制函询证基准日[%s]异常: %s", ymd, e)


def _bm_fill_card(page, card_idx, row):
    """填充第 card_idx 张卡片基础信息"""
    # 项目名称(下拉)
    _bm_click_select(page, card_idx, "projectId", row.get("项目名称"))
    # 被审计企业(弹窗)
    _bm_select_company(page, card_idx, row.get("被审计企业"))
    # 银行账号
    _bm_fill_input(page, card_idx, "confirmationAccount", row.get("银行账号"))
    # 银行名称(下拉, 自动带出联行号/省市)
    _bm_click_select(page, card_idx, "bankName", row.get("银行名称"))
    # 联行号(覆盖)
    _bm_fill_input(page, card_idx, "cnaps", row.get("银行联行号"))
    # 开户行名称
    _bm_fill_input(page, card_idx, "openBank", row.get("开户行名称"))
    # 省/市(联动下拉): 先省后市
    _bm_click_select(page, card_idx, "addressProvince", row.get("银行所在省"))
    time.sleep(1)
    if not _bm_click_select(page, card_idx, "addressCity", row.get("银行所在市")):
        # 市选择失败: 强制重选省触发联动加载市选项, 再选市
        _bm_click_select(page, card_idx, "addressProvince", row.get("银行所在省"), force=True)
        time.sleep(1)
        _bm_click_select(page, card_idx, "addressCity", row.get("银行所在市"))
    # 详细地址
    _bm_fill_input(page, card_idx, "addressDetail", row.get("银行详细地址"))
    # 内部备注(无id, 用卡片容器内placeholder定位)
    try:
        remark = row.get("内部备注")
        if remark and str(remark).strip():
            card = page.locator(".box-border").nth(card_idx)
            if card.count() > 0:
                inp = card.locator("input[placeholder*='内部备注'],textarea[placeholder*='内部备注']").first
                if inp.count() > 0:
                    inp.fill(str(remark))
                    time.sleep(0.3)
    except Exception as e:
        log.warning("批量制函内部备注异常: %s", e)
    # 询证基准日
    _bm_pick_date(page, card_idx, row.get("询证基准日"))
    # 询证信息: 全选
    try:
        card = page.locator(".box-border").nth(card_idx)
        if card.count() > 0:
            all_cb = card.locator(".el-checkbox:has-text('全选')").first
            if all_cb.count() > 0:
                cls = (all_cb.get_attribute("class") or "")
                if "is-checked" not in cls:
                    all_cb.click()
                    time.sleep(0.5)
    except Exception as e:
        log.warning("批量制函询证信息全选异常: %s", e)


def _batch_make_one_batch(page, batch_rows, common, interval, progress, start_idx, total):
    """执行一批批量制函（单窗口 ≤20 张卡片，平台实测上限）:
    进入窗口→填公共区→填卡片→保存→返回列表。返回 (results, save_err)"""
    results = []
    browser.goto(page, config.SITE + "#/confirm/list", wait=4)
    _dismiss_rules_dialog(page)  # 处理登录后引导/规则弹窗
    time.sleep(1)
    if not _js_click_text(page, "批量制函"):
        for row in batch_rows:
            results.append({"银行账号": row.get("银行账号", ""), "状态": "失败",
                            "失败原因": f"未找到批量制函入口; 按钮={_dump_buttons(page)[:12]}"})
        return results, None
    time.sleep(1.5)
    if not (_js_click_text(page, "确定") or _js_click_text(page, "确 定")):
        for row in batch_rows:
            results.append({"银行账号": row.get("银行账号", ""), "状态": "失败",
                            "失败原因": "未找到批量制函说明确认按钮"})
        return results, None
    # 条件等待批量制函窗口公共区出现（替代固定 sleep）
    if not _wait_for(page, "#feelbackAddress, #operator", timeout=6):
        log.warning("批量制函窗口公共区未出现; 按钮=%s", _dump_buttons(page)[:12])

    # 公共区
    for label, field_id in BM_COMMON_IDS.items():
        v = (common or {}).get(label)
        if v and str(v).strip():
            try:
                loc = page.locator(f"#{field_id}").first
                if loc.count() > 0 and loc.get_attribute("readonly") is None:
                    loc.fill(str(v))
                    time.sleep(0.3)
            except Exception as e:
                log.warning("公共区[%s]填充异常: %s", label, e)

    # 各卡片
    for i, row in enumerate(batch_rows):
        if i > 0:
            if not _js_click_text(page, "新增"):
                results.append({"银行账号": row.get("银行账号", ""), "状态": "失败", "失败原因": "未找到新增按钮"})
                break
            # 条件等待新卡片字段出现（替代固定 sleep）
            _wait_for(page, f"#confirmArray\\.{i}\\.projectId", timeout=4)
        _bm_fill_card(page, i, row)
        # 验证关键字段已填入（防"假成功"：空数据/定位失败时标失败）
        missing = []
        for chk, fid in (("项目名称", "projectId"), ("银行名称", "bankName"),
                         ("银行账号", "confirmationAccount")):
            if not str(row.get(chk, "")).strip():
                continue  # 模板未填则跳过
            try:
                v = page.evaluate(
                    "(id) => { const e = document.getElementById(id);"
                    " return e ? (e.value || '') : ''; }",
                    f"confirmArray.{i}.{fid}")
                if not v:
                    missing.append(chk)
            except Exception:
                pass
        if missing:
            results.append({"银行账号": row.get("银行账号", ""), "状态": "失败",
                            "失败原因": f"字段未填入: {','.join(missing)}"})
        else:
            results.append({"银行账号": row.get("银行账号", ""), "状态": "成功", "失败原因": ""})
        if progress:
            progress(start_idx + i + 1, total, results[-1])
        time.sleep(interval)

    # 保存（仅保存为待提交草稿，实测确认不会提交）
    save_err = None
    if _js_click_text(page, "保存"):
        # 条件等待保存确认弹窗（替代固定 sleep）
        _wait_for(page, ".el-dialog:visible", timeout=3)
        for _ in range(3):
            if _js_click_text(page, "确定"):
                _wait_for(page, ".el-dialog:visible", timeout=2)
            else:
                break
        time.sleep(1)
        # 验证保存结果: 只收集错误提示(成功消息 .el-message--success 不收集)
        try:
            save_err = page.eval_on_selector_all(
                ".el-message--error,.el-form-item__error",
                "els => els.map(e => e.innerText.trim()).filter(t => t && t.length < 120)")[:5]
            save_err = "; ".join(save_err) if save_err else None
        except Exception:
            save_err = None
        if save_err:
            log.warning("批量制函保存后错误提示: %s", save_err)
    else:
        save_err = "未找到保存按钮"
        log.warning("批量制函未找到保存按钮; 按钮=%s", _dump_buttons(page)[:12])
    return results, save_err


def batch_make(page, rows, common=None, interval=1.0, progress=None) -> list:
    """批量制函：一窗口多函证（#/confirm/batchMake）
    common: {回函地址, 回函联系人, 回函电话, 回函电子邮箱, 回函传真, 回函邮编,
             会计师事务所经办人姓名, 会计师事务所经办人职务, 会计师事务所经办人电话}
    rows: 与 dispatch 相同字段 + 询证基准日
    行为: 点「保存」仅保存为待提交草稿（实测确认，未提交）；
         窗口另有独立「提交」按钮（本函数不点击）。
    分批: 平台单窗口卡片上限 20 张（实测），超过自动分批（每批 ≤20 张，
         每批独立进入窗口→填卡→保存→返回列表）。"""
    results = []
    BATCH_SIZE = 20
    try:
        for b in range(0, len(rows), BATCH_SIZE):
            batch_rows = rows[b:b + BATCH_SIZE]
            if b > 0:
                log.info("批量制函分批: 第 %d 批 (%d 张)", b // BATCH_SIZE + 1, len(batch_rows))
            res, save_err = _batch_make_one_batch(
                page, batch_rows, common, interval, progress, b, len(rows))
            results.extend(res)
            if save_err:
                results.append({"银行账号": "", "状态": "失败", "失败原因": f"保存被拦截: {save_err}"})
    except Exception as e:
        results.append({"状态": "失败", "失败原因": f"{type(e).__name__}: {e}"})
    out = config.OUTPUT_DIR / f"批量制函结果_{datetime.now():%Y%m%d_%H%M%S}.xlsx"
    excel_io.write_result(out, ["银行账号", "状态", "失败原因"], results)
    return results