# -*- coding: utf-8 -*-
"""信息专区抓取：银行信息（翻页 + 逐条查看业务规则原文 + 增量更新）
设计文档: docs/ARCHITECTURE.md 板块十（银行信息抓取）
职责: 全量/增量两种模式抓取银行信息表; 增量缓存 data/bank_info_cache.json
     (按「更新时间」复用业务规则)。脆弱点: fixed-right 操作列按行索引对应。
"""
import json
import logging
import time
from datetime import datetime
from core import config, browser, excel_io

log = logging.getLogger("scraper")

BANK_HEADERS = ["银行名称", "支持格式", "支持范围", "业务处理时间", "银行类型", "更新时间", "业务规则"]
BANK_CNaps_HEADERS = ["银行名称", "银行ID", "联行号", "机构名称"]
_FORMAT_NAMES = {"1": "格式一", "2": "格式二", "3": "验资业务"}

# 增量缓存（银行名称 -> 更新时间 + 业务规则）
BANK_CACHE_FILE = config.DATA_DIR / "bank_info_cache.json"


def _click(page, text, timeout=1500):
    """通用文本点击（仅可见元素）"""
    try:
        locs = page.locator(f"text='{text}'")
        for i in range(locs.count()):
            loc = locs.nth(i)
            if loc.is_visible(timeout=timeout):
                loc.click()
                return True
    except Exception:
        pass
    return False


def _grab_rule(page) -> str:
    """抓取查看后的业务规则原文（弹窗或跳页）"""
    try:
        time.sleep(1.5)
        # 弹窗
        for sel in (".el-dialog", ".el-drawer", ".el-message-box"):
            el = page.locator(f"{sel}:visible").first
            if el.count() > 0:
                txt = el.inner_text()
                if txt.strip():
                    return txt[:10000]
        # 可能是跳页: 详情页 body 原文
        body = page.inner_text("body")
        if "银行信息" not in body[:20] or len(body) > 200:
            return body[:10000]
    except Exception:
        pass
    return ""


def _back_to_list(page):
    """从查看详情返回列表"""
    for t in ("关闭", "确定", "取 消", "取消", "返 回", "返回"):
        if _click(page, t):
            time.sleep(1.5)
            return
    # 浏览器后退
    try:
        if "#/informationZone/bankInfo" not in page.url:
            page.go_back()
            time.sleep(2)
    except Exception:
        pass


def _scrape_page_rows(page) -> list:
    """抓取当前页所有行的基础信息 + 逐条查看业务规则（fixed-right操作列）"""
    rows = []
    try:
        trs = page.eval_on_selector_all(
            ".el-table__body-wrapper tbody tr",
            "els => els.map(e => Array.from(e.children).map(td => td.innerText.trim()))")
        for idx, tr in enumerate(trs):
            if not tr or not any(tr):
                continue
            row = {
                "银行名称": tr[1] if len(tr) > 1 else "",
                "支持格式": tr[2] if len(tr) > 2 else "",
                "支持范围": tr[3] if len(tr) > 3 else "",
                "支持来函机构": tr[4] if len(tr) > 4 else "",
                "业务处理时间": tr[5] if len(tr) > 5 else "",
                "银行类型": tr[6] if len(tr) > 6 else "",
                "更新时间": tr[7] if len(tr) > 7 else "",
                "业务规则": "",
            }
            # 点 fixed-right 对应行的「查看」→ 跳详情页 → 抓业务规则原文 → 返回
            try:
                fr_tr = page.locator(".el-table__fixed-right tbody tr").nth(idx)
                view = fr_tr.locator("span:text('查看'),a:text('查看'),.el-button:text('查看')").first
                if view.count() > 0:
                    try:
                        view.click(force=True, timeout=4000)
                    except Exception:
                        view.scroll_into_view_if_needed()
                        view.click(force=True, timeout=4000)
                    time.sleep(3)
                    # 详情页 body 原文（业务规则），去掉页面导航噪音
                    rule = page.inner_text("body")[:12000]
                    for key in ("银行名称：", "银行名称:"):
                        idx = rule.find(key)
                        if idx >= 0:
                            rule = rule[idx:]
                            break
                    row["业务规则"] = rule
                    log.info("  业务规则[%s]: %d字", row["银行名称"], len(rule))
                    # 返回列表页
                    page.go_back()
                    time.sleep(2.5)
                else:
                    log.warning("第%d行fixed-right无查看按钮", idx + 1)
            except Exception as e:
                log.warning("第%d行查看失败: %s", idx + 1, e)
            rows.append(row)
    except Exception as e:
        log.warning("抓取当前页失败: %s", e)
    return rows


def _load_bank_cache() -> dict:
    """加载银行信息缓存 {银行名称: {更新时间, 业务规则}}"""
    try:
        if BANK_CACHE_FILE.exists():
            return json.loads(BANK_CACHE_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _save_bank_cache(cache: dict):
    try:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        BANK_CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        log.warning("缓存保存失败: %s", e)


def _fetch_detail_rule(page) -> str:
    """点查看进详情页抓业务规则原文（需先点查看）"""
    try:
        time.sleep(3)
        rule = page.inner_text("body")[:12000]
        for key in ("银行名称：", "银行名称:"):
            idx = rule.find(key)
            if idx >= 0:
                rule = rule[idx:]
                break
        return rule
    except Exception:
        return ""


def scrape_bank_info_incremental(page, max_rows: int = 0) -> str:
    """增量抓取银行信息：对比缓存更新时间，只重抓变化/新增银行
    返回输出文件路径；结果含增量统计
    """
    cache = _load_bank_cache()
    stats = {"新增": 0, "更新": 0, "复用": 0}
    browser.goto(page, config.SITE + "#/informationZone/bankInfo", wait=5)
    time.sleep(2)
    all_rows = []
    collected = 0
    total_pages = 1
    try:
        pager = page.locator(".el-pager li.number")
        nums = [int(t.strip()) for t in pager.all_inner_texts() if t.strip().isdigit()]
        if nums:
            total_pages = max(nums)
    except Exception:
        pass
    log.info("银行信息共 %d 页（增量模式）", total_pages)

    for pg in range(1, total_pages + 1):
        if pg > 1:
            try:
                btn = page.locator(f".el-pager li.number:text-is('{pg}')").first
                if btn.count() > 0:
                    btn.click()
                    time.sleep(3)
            except Exception as e:
                log.warning("翻页到%d失败: %s", pg, e)
        # 抓列表页（快，不查看详情）
        try:
            trs = page.eval_on_selector_all(
                ".el-table__body-wrapper tbody tr",
                "els => els.map(e => Array.from(e.children).map(td => td.innerText.trim()))")
        except Exception:
            trs = []
        for tr in trs:
            if not tr or not any(tr):
                continue
            bank = tr[1] if len(tr) > 1 else ""
            row = {
                "银行名称": bank,
                "支持格式": tr[2] if len(tr) > 2 else "",
                "支持范围": tr[3] if len(tr) > 3 else "",
                "支持来函机构": tr[4] if len(tr) > 4 else "",
                "业务处理时间": tr[5] if len(tr) > 5 else "",
                "银行类型": tr[6] if len(tr) > 6 else "",
                "更新时间": tr[7] if len(tr) > 7 else "",
                "业务规则": "",
            }
            cached = cache.get(bank)
            if cached and cached.get("更新时间") == row["更新时间"]:
                # 复用缓存
                row["业务规则"] = cached.get("业务规则", "")
                stats["复用"] += 1
            else:
                # 新增或更新：点查看抓详情
                stats["新增" if not cached else "更新"] += 1
                try:
                    # 定位该行在 fixed-right 的查看按钮
                    tr_idx = trs.index(tr)
                    fr_tr = page.locator(".el-table__fixed-right tbody tr").nth(tr_idx)
                    view = fr_tr.locator("span:text('查看'),a:text('查看'),.el-button:text('查看')").first
                    if view.count() > 0:
                        try:
                            view.click(force=True, timeout=4000)
                        except Exception:
                            view.scroll_into_view_if_needed()
                            view.click(force=True, timeout=4000)
                        row["业务规则"] = _fetch_detail_rule(page)
                        page.go_back()
                        time.sleep(2.5)
                        log.info("  重抓[%s]: %d字", bank, len(row["业务规则"]))
                except Exception as e:
                    log.warning("  [%s]详情抓取失败: %s", bank, e)
            # 更新缓存
            cache[bank] = {"更新时间": row["更新时间"], "业务规则": row["业务规则"]}
            all_rows.append(row)
            collected += 1
            if max_rows and collected >= max_rows:
                all_rows = all_rows[:max_rows]
                break
        if max_rows and collected >= max_rows:
            break

    _save_bank_cache(cache)
    out = config.OUTPUT_DIR / "银行信息.xlsx"
    excel_io.write_result(out, BANK_HEADERS, all_rows)
    log.info("增量完成: %d 条 (%s) -> %s", len(all_rows), stats, out)
    return str(out)


def scrape_bank_info(page, max_rows: int = 0) -> str:
    """银行信息全量抓取（翻页 + 逐条查看业务规则原文）——首次初始化用
    max_rows>0 时只抓前 N 行（用于验证）"""
    browser.goto(page, config.SITE + "#/informationZone/bankInfo", wait=5)
    time.sleep(2)
    all_rows = []
    collected = 0
    total_pages = 1
    try:
        pager = page.locator(".el-pager li.number")
        nums = [int(t.strip()) for t in pager.all_inner_texts() if t.strip().isdigit()]
        if nums:
            total_pages = max(nums)
    except Exception:
        pass
    log.info("银行信息共 %d 页（全量模式）", total_pages)

    for pg in range(1, total_pages + 1):
        if pg > 1:
            try:
                btn = page.locator(f".el-pager li.number:text-is('{pg}')").first
                if btn.count() > 0:
                    btn.click()
                    time.sleep(3)
            except Exception as e:
                log.warning("翻页到%d失败: %s", pg, e)
        log.info("抓取第 %d 页...", pg)
        page_rows = _scrape_page_rows(page)
        all_rows.extend(page_rows)
        collected += len(page_rows)
        if max_rows and collected >= max_rows:
            all_rows = all_rows[:max_rows]
            break

    out = config.OUTPUT_DIR / "银行信息.xlsx"
    excel_io.write_result(out, BANK_HEADERS, all_rows)
    log.info("完成: %d 条银行 -> %s", len(all_rows), out)
    return str(out)


def _format_names(format_type) -> str:
    """formatType（如 '2,3'）→ '格式二,验资业务'（与页面一致的英文逗号分隔）。"""
    return ",".join(_FORMAT_NAMES.get(p.strip(), p.strip())
                    for p in str(format_type or "").split(",") if p.strip())


def _decode_rule(content_text) -> str:
    """业务规则原文：base64 → URL 解码 → 保留段落排版的纯文本。
    <p>/<br>/<div>/<li>/<h*> 转换行，<li> 加项目符号，<td> 用制表符，其余标签去除。"""
    import base64
    import re as _re
    import urllib.parse as _up
    ct = str(content_text or "")
    if not ct:
        return ""
    try:
        html = _up.unquote(base64.b64decode(ct).decode("utf-8", "ignore"))
    except Exception:
        html = ct
    html = _re.sub(r"<\s*br\s*/?\s*>", "\n", html, flags=_re.I)
    html = _re.sub(r"<\s*/\s*(?:p|div|li|tr|h[1-6])\s*>", "\n", html, flags=_re.I)
    html = _re.sub(r"<\s*li[^>]*>", "• ", html, flags=_re.I)
    html = _re.sub(r"<\s*/\s*td\s*>", "\t", html, flags=_re.I)
    text = _re.sub(r"<[^>]+>", "", html)
    for a, b in (("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"),
                 ("&quot;", '"'), ("&#39;", "'"), ("&ldquo;", "“"), ("&rdquo;", "”")):
        text = text.replace(a, b)
    lines = [_re.sub(r"[ \t\u3000]+", " ", ln).replace("\t", " | ").strip()
             for ln in text.split("\n")]
    out, blank = [], 0
    for ln in lines:
        if ln == "":
            blank += 1
            if blank <= 1:
                out.append("")
        else:
            blank = 0
            out.append(ln)
    return "\n".join(out).strip()


def _write_cnaps_workbook(path, cnaps_rows, multiples):
    """写联行号文件：Sheet「联行号」明细 + Sheet「联行号不唯一」仅列总行名称。"""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "联行号"
    ws.append(BANK_CNaps_HEADERS)
    for r in cnaps_rows:
        ws.append([r.get(h, "") for h in BANK_CNaps_HEADERS])
    ws2 = wb.create_sheet("联行号不唯一")
    ws2.append(["银行名称", "联行号数量"])
    for name, n in multiples:
        ws2.append([name, n])
    wb.save(path)


def _write_bank_workbook(path, rows):
    """写银行信息表：表头加粗、业务规则列自动换行 + 加宽（保留原文排版）。"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = "银行信息"
    ws.append(BANK_HEADERS)
    for c in range(1, len(BANK_HEADERS) + 1):
        cell = ws.cell(row=1, column=c)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="4472C4")
    for r in rows:
        ws.append([r.get(h, "") for h in BANK_HEADERS])
    if "业务规则" in BANK_HEADERS:
        col = BANK_HEADERS.index("业务规则") + 1
        ws.column_dimensions[get_column_letter(col)].width = 100
        for row in range(2, ws.max_row + 1):
            ws.cell(row=row, column=col).alignment = Alignment(wrap_text=True, vertical="top")
    wb.save(path)


def scrape_bank_info_api(session_file=None, log=None, progress=None) -> str:
    """API 抓取银行信息（快）：拉全量 → 按更新时间增量 → 提取联行号。
    输出：银行信息_<时间>.xlsx（主表）+ 银行联行号_<时间>.xlsx（联行号单独表）。
    返回主表路径。"""
    def _log(m):
        if log:
            log(m)

    from core import api as _api
    cache = _load_bank_cache()
    items = _api.list_bank_info(session_file=session_file)
    _log(f"银行信息 {len(items)} 条（API）")
    a = _api._Api(_api.ensure_token(session_file), _log)
    stats = {"新增": 0, "更新": 0, "复用": 0}
    rows, cnaps_rows = [], []
    total = len(items)
    for i, it in enumerate(items, 1):
        bank = it.get("bankName") or ""
        bank_id = it.get("bankId") or ""
        upd = it.get("lstModiTime") or ""
        c = cache.get(bank)
        if c and c.get("更新时间") == upd:
            clist = c.get("cnaps") or []
            rule = c.get("业务规则", "")
            stats["复用"] += 1
            state = "复用"
        else:
            stats["新增" if not c else "更新"] += 1
            state = "新增" if not c else "更新"

            def _fetch(fn):
                try:
                    return fn()
                except Exception as e:
                    _log(f"  [{bank}] 取数失败({type(e).__name__})，尝试续期重试...")
                    a.token = _api.ensure_token(session_file)
                    return fn()

            try:
                lst = _fetch(lambda: a.cnaps_list(bank_id))
            except Exception as e:
                lst = []
                _log(f"  [{bank}] 联行号获取失败: {e}")
            clist = [{"cnaps": x.get("cnaps") or "", "organizationName": x.get("organizationName") or ""}
                     for x in lst if x.get("cnaps")]
            rule = ""
            try:
                det = _fetch(lambda: a.bank_detail(it.get("contentId")))
                rule = _decode_rule(det.get("contentText"))
            except Exception as e:
                _log(f"  [{bank}] 规则原文获取失败: {e}")
            cache[bank] = {"更新时间": upd, "cnaps": clist, "业务规则": rule}
        cnaps_txt = ";".join(x["cnaps"] for x in clist)
        for x in clist:
            cnaps_rows.append({"银行名称": bank, "银行ID": bank_id,
                               "联行号": x["cnaps"], "机构名称": x["organizationName"]})
        rows.append({
            "银行名称": bank,
            "支持格式": _format_names(it.get("formatType")),
            "支持范围": str(it.get("supportContent") or "").replace("\r", "").replace("\n", "").strip(),
            "业务处理时间": "7*24" if it.get("isSevenDays") else "非7*24",
            "银行类型": it.get("bankType") or "",
            "更新时间": upd,
            "业务规则": rule,
        })
        if progress:
            progress(i, total,
                     {"银行账号": bank, "状态": state, "失败原因": ""})

    _save_bank_cache(cache)
    out = config.OUTPUT_DIR / "银行信息.xlsx"
    try:
        _write_bank_workbook(out, rows)
    except Exception as e:
        _log(f"银行信息写入失败（可能被 Excel 打开）：{e}")
        raise
    # 联行号文件：Sheet1 明细 + Sheet2「联行号不唯一」（仅总行名称）
    from collections import Counter
    cnt = Counter(r["银行名称"] for r in cnaps_rows)
    multiples = sorted([(b, n) for b, n in cnt.items() if n > 1],
                       key=lambda x: -x[1])
    out2 = config.OUTPUT_DIR / "银行联行号.xlsx"
    _write_cnaps_workbook(out2, cnaps_rows, multiples)
    _log(f"完成: {len(rows)} 家银行, 联行号 {len(cnaps_rows)} 条, 联行号不唯一 {len(multiples)} 家 {stats} -> {out}")
    return str(out)