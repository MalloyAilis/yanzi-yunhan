# -*- coding: utf-8 -*-
"""批量下载：按公司清单逐个筛选→勾选→批量下载(ZIP)→按公司归档→增量标记
设计文档: docs/ARCHITECTURE.md 板块九（批量下载）
职责: 每公司走 重置筛选→公司筛选→查询→跨页勾选→批量下载→解压归档,
     增量状态存 data/download_state.json(已下 ids 全命中则跳过)。
"""
import json
import time
import zipfile
from datetime import datetime
from pathlib import Path

from core import config, browser, excel_io


# --------------------------------------------------------------------------
# 通用交互
# --------------------------------------------------------------------------
def _js_click(page, text):
    """JS 点击可见文本（兼容 SPAN.operaBtn 等非 button 元素）"""
    try:
        return page.evaluate("""(text) => {
            const nodes = [...document.querySelectorAll('span,a,div,button,.el-button,[class*=btn],[class*=opera]')];
            const t = nodes.filter(n => n.offsetParent !== null && (n.innerText||'').trim() === text);
            if (t.length > 0) { t[0].click(); return true; }
            return false;
        }""", text)
    except Exception:
        return False


def _dismiss(page):
    for _ in range(6):
        try:
            if page.locator("text=已阅读并同意").first.is_visible(timeout=1000):
                page.locator("text=已阅读并同意").first.click(); time.sleep(1.5); continue
            if page.locator("button:text('下一步')").first.is_visible(timeout=1000):
                page.locator("button:text('下一步')").first.click(); time.sleep(1.5); continue
            if page.locator("button:text('关闭')").first.is_visible(timeout=1000):
                page.locator("button:text('关闭')").first.click(); time.sleep(1.5); continue
        except Exception:
            pass
        break


def _select_company_filter(page, name):
    """筛选区-公司名称(el-select)：点开→输入搜索→选匹配项"""
    try:
        form = page.locator(".el-form-item", has_text="公司名称").first
        if form.count() == 0:
            return False
        sel = form.locator(".el-select").first
        sel.click()
        time.sleep(1.5)
        # 可搜索：输入框
        try:
            inp = page.locator(".el-select-dropdown:visible input").first
            if inp.count() > 0:
                inp.fill(str(name))
                time.sleep(1.5)
        except Exception:
            pass
        items = page.locator(".el-select-dropdown:visible .el-select-dropdown__item")
        n = items.count()
        for i in range(n):
            t = (items.nth(i).inner_text() or "").strip()
            if t == str(name):
                items.nth(i).click()
                time.sleep(1)
                return True
        # 未精确匹配：尝试包含
        for i in range(n):
            t = (items.nth(i).inner_text() or "").strip()
            if str(name) in t:
                items.nth(i).click()
                time.sleep(1)
                return True
        page.keyboard.press("Escape")
        return False
    except Exception as e:
        print(f"[批量下载] 公司筛选异常: {e}")
        return False


def _read_rows(page):
    """读取当前页表格行 -> list[dict]，列: 函证编号/项目名称/银行名称/公司名称/状态等"""
    out = []
    try:
        trs = page.eval_on_selector_all(
            ".el-table__body-wrapper tbody tr",
            "els => els.map(e => Array.from(e.children).map(td => (td.innerText||'').trim()))")
        heads = ["序号", "函证编号", "项目名称", "银行名称", "公司名称",
                 "企业联系人", "企业联系方式", "提交人", "状态", "操作",
                 "函证方式", "提交时间", "回函时间"]
        for tr in trs:
            if not tr or not any(tr):
                continue
            d = {}
            for i, h in enumerate(heads):
                d[h] = tr[i] if i < len(tr) else ""
            out.append(d)
    except Exception:
        pass
    return out


def _count_checked(page):
    """统计当前已勾选行数（表头全选框若半选/全选）"""
    try:
        return page.evaluate("""() => {
            let n = 0;
            for (const cb of document.querySelectorAll('.el-table__body .el-checkbox')) {
                if (cb.className.includes('is-checked')) n++;
            }
            return n;
        }""")
    except Exception:
        return 0


def _check_all_rows(page):
    """勾选当前页所有行复选框（若未全选）"""
    try:
        return page.evaluate("""() => {
            const boxes = [...document.querySelectorAll('.el-table__body .el-checkbox')];
            let clicked = 0;
            for (const cb of boxes) {
                if (!cb.className.includes('is-checked')) {
                    cb.click(); clicked++;
                }
            }
            return clicked;
        }""")
    except Exception as e:
        print(f"[批量下载] 勾选异常: {e}")
        return 0


def _has_next_page(page):
    """是否有下一页（el-pagination next 按钮可用）"""
    try:
        return page.evaluate("""() => {
            const next = document.querySelector('.el-pagination .btn-next');
            if (!next) return false;
            if (next.className.includes('disabled')) return false;
            return next.offsetParent !== null;
        }""")
    except Exception:
        return False


def _next_page(page):
    try:
        return page.evaluate("""() => {
            const next = document.querySelector('.el-pagination .btn-next');
            if (next && !next.className.includes('disabled')) { next.click(); return true; }
            return false;
        }""")
    except Exception:
        return False


def _page_count(page):
    """总页数（从 el-pagination 文本解析）"""
    try:
        return page.evaluate("""() => {
            const p = document.querySelector('.el-pagination');
            if (!p) return 1;
            const t = p.innerText;
            const m = t.match(/共\\s*(\\d+)\\s*页/);
            if (m) return parseInt(m[1]);
            // 倒数第2个页码数字(active 后面)
            const nums = [...p.querySelectorAll('li.number')].map(li => parseInt(li.innerText)).filter(n => !isNaN(n));
            return nums.length ? Math.max(...nums) : 1;
        }""")
    except Exception:
        return 1


def _download_batch(page, save_to):
    """点击「批量下载」并保存 ZIP 到 save_to。返回 (ok, msg)"""
    try:
        with page.expect_download(timeout=60000) as dl_info:
            if not _js_click(page, "批量下载"):
                return False, "未找到批量下载按钮"
        dl = dl_info.value
        # 平台可能弹确认框
        time.sleep(1)
        _js_click(page, "确定")
        _js_click(page, "确 定")
        dl.save_as(str(save_to))
        sz = save_to.stat().st_size if save_to.exists() else 0
        return (True, f"ZIP已保存({sz}字节)") if sz > 0 else (False, "ZIP为空文件")
    except Exception as e:
        # 无下载事件：可能弹窗/提示
        _js_click(page, "确定")
        _js_click(page, "确 定")
        return False, f"{type(e).__name__}: {e}"


def _unzip(zip_path, target_dir):
    """解压 zip 到目标目录（ZIP文件名+内容按公司归档）"""
    try:
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(str(target_dir))
        return True
    except Exception:
        # 非标准 zip 或解压失败：保留原 zip
        return False


# --------------------------------------------------------------------------
# 状态管理（增量标记）
# --------------------------------------------------------------------------
def _load_state():
    if config.DOWNLOAD_STATE_FILE.exists():
        try:
            return json.loads(config.DOWNLOAD_STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_state(state):
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.DOWNLOAD_STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2),
                                          encoding="utf-8")


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------
def batch_download_by_company(page, company_list: list, progress=None,
                              root_dir=None, interval: float = 1.5) -> dict:
    """按公司清单逐个筛选下载回函附件（ZIP 打包）

    流程: 重置筛选区 → 公司名称筛选 → 查询 → 翻页勾选全部 → 批量下载ZIP → 按公司归档
    增量: download_state.json 记录每公司已下载函证编号；全部已下载则跳过。
    返回 {公司名: {状态, 下载数, 失败原因}}
    """
    root = Path(root_dir) if root_dir else config.DOWNLOAD_DIR
    root.mkdir(parents=True, exist_ok=True)
    state = _load_state()
    results = {}
    browser.goto(page, config.SITE + "#/confirm/list", wait=5)
    _dismiss(page)
    time.sleep(1)

    for idx, company in enumerate(company_list, 1):
        rec = {"状态": "失败", "下载数": 0, "失败原因": ""}
        company_dir = root / _safe_dirname(company)
        try:
            # 1. 清空筛选区
            _js_click(page, "重置")
            time.sleep(2)

            # 2. 公司名称筛选
            if not _select_company_filter(page, company):
                rec["失败原因"] = "筛选区未找到公司名称或选项"
                results[company] = rec
                if progress:
                    progress(idx, len(company_list), {company: rec})
                continue

            # 3. 查询
            if not _js_click(page, "查询"):
                rec["失败原因"] = "未找到查询按钮"
                results[company] = rec
                if progress:
                    progress(idx, len(company_list), {company: rec})
                continue
            time.sleep(4)
            _dismiss(page)
            time.sleep(1)

            # 4. 收集全部函证编号（跨页） + 勾选
            ids_all = []
            for _ in range(200):  # 页数上限保护
                rows = _read_rows(page)
                for r in rows:
                    lid = r.get("函证编号", "")
                    if lid:
                        ids_all.append(lid)
                _check_all_rows(page)
                time.sleep(0.5)
                if not _has_next_page(page):
                    break
                _next_page(page)
                time.sleep(3)
                _dismiss(page)

            ids_all = list(dict.fromkeys(ids_all))  # 去重保序
            if not ids_all:
                rec["状态"] = "跳过"
                rec["失败原因"] = "该公司无函证"
                results[company] = rec
                if progress:
                    progress(idx, len(company_list), {company: rec})
                continue

            # 5. 增量判断：全部已下载则跳过
            prev = state.get(company, {}).get("ids", [])
            new_ids = [x for x in ids_all if x not in prev]
            if not new_ids:
                rec["状态"] = "跳过"
                rec["失败原因"] = f"已下载({len(prev)}条)，无新增"
                rec["下载数"] = len(prev)
                results[company] = rec
                if progress:
                    progress(idx, len(company_list), {company: rec})
                continue

            # 6. 批量下载 ZIP（当前勾选 = 所有页已勾选）
            company_dir.mkdir(parents=True, exist_ok=True)
            zip_path = company_dir / f"回函附件_{datetime.now():%Y%m%d_%H%M%S}.zip"
            ok, msg = _download_batch(page, zip_path)
            if not ok:
                rec["失败原因"] = f"下载失败: {msg}"
                results[company] = rec
                if progress:
                    progress(idx, len(company_list), {company: rec})
                continue

            # 7. 解压归档
            if _unzip(zip_path, company_dir):
                rec["解压"] = True
            rec["状态"] = "成功"
            rec["下载数"] = len(ids_all)
            rec["ZIP"] = zip_path.name
            # 8. 更新状态
            state[company] = {"ids": ids_all, "last_download": datetime.now().isoformat()}
            _save_state(state)
        except Exception as e:
            rec["失败原因"] = f"{type(e).__name__}: {e}"
        results[company] = rec
        if progress:
            progress(idx, len(company_list), {company: rec})
        time.sleep(interval)
    return results


def _safe_dirname(name: str) -> str:
    for ch in '\\/:*?"<>|':
        name = name.replace(ch, "_")
    return name.strip() or "未命名"