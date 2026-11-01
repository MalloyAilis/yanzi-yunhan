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


def _match_name(template, option_text) -> bool:
    """判断模板名是否匹配下拉选项文本（抽成纯函数便于单独自检）。

    平台会把「被审计企业」名称中间字符打码（如 示例企业***理有限公司），
    所以等值比较永远不成立，必须在最后用 config.name_matches 做归一化兜底。
    顺序：精确相等 → 包含 → 归一化(去空白/星号)匹配。
    """
    a = str(template)
    b = (option_text or "").strip()
    if b == a:
        return True
    if a in b:
        return True
    return config.name_matches(a, b)


def _select_company_filter(page, name):
    """筛选区-公司名称(el-select)：点开→输入搜索→选匹配项

    兼容平台打码名称：等值/包含不中时用 config.name_matches 归一化兜底；
    若输入搜索后下拉只剩 1 个可见选项，则直接选它（平台已按输入过滤，唯一结果即答案）。
    """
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
        # 仅收集「可见」选项的文本与下标（过滤后隐藏项不应参与判定）
        vis_idx, opts = [], []
        for i in range(n):
            try:
                if not items.nth(i).is_visible():
                    continue
            except Exception:
                pass
            t = (items.nth(i).inner_text() or "").strip()
            vis_idx.append(i)
            opts.append(t)
        # 逐项匹配：精确相等 / 包含 / 归一化兜底
        for k, i in enumerate(vis_idx):
            if _match_name(name, opts[k]):
                items.nth(i).click()
                time.sleep(1)
                return True
        # 兜底：输入搜索后下拉只剩 1 个可见选项，直接选它
        if len(vis_idx) == 1:
            items.nth(vis_idx[0]).click()
            time.sleep(1)
            return True
        page.keyboard.press("Escape")
        # 未命中排错信息：模板名 + 当前可见选项(最多5个)；打印失败不应影响主流程
        try:
            print(f"[批量下载] 公司筛选未命中: 模板名={name!r} 可选项={opts[:5]!r}")
        except Exception:
            pass
        return False
    except Exception as e:
        print(f"[批量下载] 公司筛选异常: {e}")
        return False


def _clear_status_filter(page) -> int:
    """循环点击「状态」表单项里的 tag 关闭按钮，直到清空；返回清掉的个数。

    平台「状态」是多选控件，默认选中「待提交(事务所)」，而该视图在很多账号下是空的；
    不清掉这个 tag，按「公司名称」查询会一条都查不到（批量下载踩过这个坑）。
    tag 关闭按钮实测为 i.el-tag__close.el-icon-close（不是单选的 .el-icon-circle-close）。
    """
    cleared = 0
    try:
        form = page.locator(".el-form-item", has_text="状态").first
        for _ in range(20):  # 循环收敛；上限保护避免死循环
            close = form.locator(".el-select__tags .el-tag .el-tag__close")
            before = close.count()
            if before == 0:
                break
            try:
                close.first.click()
            except Exception:
                break
            cleared += 1
            time.sleep(0.4)
            # 点完没减少说明这个 × 点不动（平台改版等），立刻停手，
            # 否则会白等满整个循环上限，看起来像卡死。
            try:
                if close.count() >= before:
                    break
            except Exception:
                break
    except Exception:
        pass
    return cleared


def _select_status_filter(page, statuses) -> int:
    """设置「状态」筛选：先清空已有 tag，再按 statuses 逐项选中；返回选中个数。

    statuses 为空时只清空（＝不限状态）——默认行为，也是让「按公司筛选」生效的关键。
    下拉在关闭时是 display:none，必须带 :visible。
    """
    _clear_status_filter(page)
    selected = 0
    try:
        if statuses:
            form = page.locator(".el-form-item", has_text="状态").first
            form.locator(".el-select").first.click()
            time.sleep(1)
            items = page.locator(".el-select-dropdown:visible .el-select-dropdown__item")
            n = items.count()
            for i in range(n):
                try:
                    t = (items.nth(i).inner_text() or "").strip()
                    if t in statuses:  # 多选控件：逐个点击，下拉保持展开
                        items.nth(i).click()
                        selected += 1
                        time.sleep(0.5)
                except Exception:
                    continue
    except Exception:
        pass
    try:
        page.keyboard.press("Escape")
    except Exception:
        pass
    return selected


def _read_rows(page):
    """读取当前页表格行 -> list[dict]

    列 key 从页面表头动态读取，严格保持下标与单元格一一对应
    （首列是选择列无文字、末尾可能有 is-hidden / gutter 列，都保留下标避免整行错位）。
    """
    out = []
    # 动态表头：th 文本(trim)；gutter 列置空，但保留下标
    heads = []
    try:
        ths = page.eval_on_selector_all(
            ".el-table__header-wrapper thead th",
            "els => els.map(e => ({txt: (e.innerText||'').trim(), "
            "gutter: (e.className||'').includes('gutter')}))")
        for th in ths or []:
            heads.append("" if th.get("gutter") else (th.get("txt") or ""))
    except Exception:
        heads = []
    if not heads:
        # 回退：表头读取失败时用既有写死列名，保证不崩
        heads = ["序号", "函证编号", "项目名称", "银行名称", "公司名称",
                 "企业联系人", "企业联系方式", "提交人", "状态", "操作",
                 "函证方式", "提交时间", "回函时间"]
    try:
        trs = page.eval_on_selector_all(
            ".el-table__body-wrapper tbody tr",
            "els => els.map(e => Array.from(e.children).map(td => (td.innerText||'').trim()))")
        for tr in trs:
            if not tr or not any(tr):
                continue
            d = {}
            for i, cell in enumerate(tr):
                if cell == "":
                    continue  # 空 td 跳过
                key = heads[i] if i < len(heads) and heads[i] else f"col{i}"
                d[key] = cell
            out.append(d)
    except Exception:
        pass
    return out


def _count_checked(page):
    """统计当前已勾选行数（按 tbody tr 逐行统计，避免固定列重复计数）"""
    try:
        return page.evaluate("""() => {
            let n = 0;
            for (const tr of document.querySelectorAll('.el-table__body-wrapper tbody tr')) {
                const cb = tr.querySelector('.el-checkbox');
                if (cb && cb.className.includes('is-checked')) n++;
            }
            return n;
        }""")
    except Exception:
        return 0


def _check_all_rows(page):
    """勾选当前页所有行复选框（按 tbody tr 逐行点 .el-checkbox__inner）"""
    try:
        return page.evaluate("""() => {
            let clicked = 0;
            for (const tr of document.querySelectorAll('.el-table__body-wrapper tbody tr')) {
                const cb = tr.querySelector('.el-checkbox');
                if (cb && !cb.className.includes('is-checked')) {
                    const inner = tr.querySelector('.el-checkbox__inner');
                    if (inner) { inner.click(); clicked++; }
                }
            }
            return clicked;
        }""")
    except Exception as e:
        print(f"[批量下载] 勾选异常: {e}")
        return 0


def _page_downloadable_rows(page) -> list:
    """返回当前页「操作列含下载入口」的行信息，每项含 {"函证编号", "状态"}。

    关键坑：「操作」列 td 带 is-hidden，innerText 恒为空，必须用 innerHTML 判 /下载/。
    函证编号复用 _read_rows 的动态表头映射（保证是真实编号而非序号）；
    可下载标记按下标与 _read_rows 结果对齐（数据行不会全空，故下标一一对应）。
    """
    rows = _read_rows(page)
    try:
        flags = page.eval_on_selector_all(
            ".el-table__body-wrapper tbody tr",
            "els => els.map(e => { const tds = e.children; "
            "const last = tds[tds.length - 1]; "
            "return /下载/.test(last ? (last.innerHTML || '') : ''); })")
    except Exception:
        flags = []
    out = []
    for i, r in enumerate(rows):
        if i < len(flags) and flags[i]:
            out.append({"函证编号": r.get("函证编号", ""), "状态": r.get("状态", "")})
    return out


def _check_downloadable_rows(page) -> int:
    """只勾选「可下载」的行（操作列 innerHTML 含「下载」）；返回真正点击的行数"""
    try:
        return page.evaluate("""() => {
            let clicked = 0;
            for (const tr of document.querySelectorAll('.el-table__body-wrapper tbody tr')) {
                const tds = tr.children;
                const last = tds[tds.length - 1];
                if (!last || !/下载/.test(last.innerHTML || '')) continue;
                const cb = tr.querySelector('.el-checkbox');
                if (cb && !cb.className.includes('is-checked')) {
                    const inner = tr.querySelector('.el-checkbox__inner');
                    if (inner) { inner.click(); clicked++; }
                }
            }
            return clicked;
        }""")
    except Exception as e:
        print(f"[批量下载] 勾选异常: {e}")
        return 0


# 判断 Element UI 分页「下一页」按钮是否禁用。必须多种方式一起判：
# 实测该平台用**原生 disabled 属性**（class 仅 'btn-next'，不含 'disabled' 字样），
# 只判 className 会把「只有一页」误判成「永远有下一页」，配合逐页下载会重复下载同一个包。
_DISABLED_JS = """
const nextDisabled = (b) => {
    if (!b) return true;
    if (b.hasAttribute('disabled') || b.disabled === true) return true;
    if ((b.className || '').includes('disabled')) return true;
    if (b.getAttribute('aria-disabled') === 'true') return true;
    return false;
};
"""


def _has_next_page(page):
    """是否有下一页（下一页按钮存在、可见且未被禁用）"""
    try:
        return page.evaluate("""() => {
            """ + _DISABLED_JS + """
            const next = document.querySelector('.el-pagination .btn-next');
            if (nextDisabled(next)) return false;
            return next.offsetParent !== null;
        }""")
    except Exception:
        return False


def _next_page(page):
    """点下一页；按钮禁用时直接返回 False（不去点，避免无效点击/死循环）"""
    try:
        return page.evaluate("""() => {
            """ + _DISABLED_JS + """
            const next = document.querySelector('.el-pagination .btn-next');
            if (nextDisabled(next)) return false;
            next.click();
            return true;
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


def _visible_message(page):
    """返回当前可见的 .el-message__content 文本（平台提示 toast），无则 None"""
    try:
        m = page.locator(".el-message__content:visible").first
        if m.count() > 0:
            return (m.inner_text() or "").strip() or None
    except Exception:
        pass
    return None


def _click_confirm_box(page):
    """若弹出 .el-message-box 确认框则点「确定/确 定」，返回是否点了"""
    try:
        box = page.locator(".el-message-box:visible").first
        if box.count() > 0:
            _js_click(page, "确定")
            _js_click(page, "确 定")
            return True
    except Exception:
        pass
    return False


def _download_batch(page, save_to):
    """点击「批量下载」并保存 ZIP 到 save_to。返回 (ok, msg)

    改为轮询等待（每 0.5s，总上限 60s）：收到 download 事件即保存；
    平台拒绝时会在几秒内弹可见的 .el-message__content 提示，此时立即返回，
    不再死等 60s；出现 .el-message-box 确认框则点「确定」后继续等待。
    """
    holder = {}

    def _on_download(d):
        holder["dl"] = d

    try:
        try:
            page.on("download", _on_download)
        except Exception:
            pass
        if not _js_click(page, "批量下载"):
            return False, "未找到批量下载按钮"
        deadline = time.time() + 60
        while time.time() < deadline:
            dl = holder.get("dl")
            if dl is not None:  # 优先判定成功，避免被残留 toast 误判
                dl.save_as(str(save_to))
                sz = save_to.stat().st_size if save_to.exists() else 0
                return (True, f"ZIP已保存({sz}字节)") if sz > 0 else (False, "ZIP为空文件")
            msg = _visible_message(page)
            if msg:
                return False, f"平台提示：{msg}"
            if _click_confirm_box(page):
                time.sleep(0.5)
                continue
            time.sleep(0.5)
        return False, "TimeoutError: 等待下载或平台提示超时(60s)"
    except Exception as e:
        # 无下载事件：可能弹窗/提示
        _js_click(page, "确定")
        _js_click(page, "确 定")
        return False, f"{type(e).__name__}: {e}"
    finally:
        try:
            page.remove_listener("download", _on_download)
        except Exception:
            pass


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
                              root_dir=None, interval: float = 1.5, statuses=None) -> dict:
    """按公司清单逐个筛选下载回函附件（ZIP 打包）

    流程: 重置筛选区 → 状态筛选 → 公司名称筛选 → 查询 → 逐页勾选/下载 → 按公司归档
    增量: download_state.json 记录每公司已下载函证编号；全部已下载则跳过。
    statuses: 要选中的状态列表；None 用 config.DOWNLOAD_STATUSES（默认「待验收」）；
              传 [] 表示不限（仅清除平台默认的「待提交(事务所)」tag）。
    返回 {公司名: {状态, 下载数, 成功页数, 失败原因}}
    """
    if statuses is None:
        statuses = config.DOWNLOAD_STATUSES  # 默认走「待验收」
    # root_dir 未显式传入时，本次运行生成专属新目录（不覆盖）：output/批量下载_YYYYMMDD_NN/
    root = Path(root_dir) if root_dir else config.next_dated_path(config.OUTPUT_DIR, "批量下载", ext="")
    root.mkdir(parents=True, exist_ok=True)
    if progress:
        progress(0, len(company_list), f"归档目录：{root}")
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

            # 2. 状态筛选：重置会把默认「待提交(事务所)」tag 加回来，必须在此清除/重选
            _select_status_filter(page, statuses)
            if statuses:
                status_desc = "、".join(statuses)
            else:
                status_desc = "不限（已清除默认的待提交）"
            try:
                print(f"[批量下载] 状态筛选: {status_desc}")
            except Exception:
                pass

            # 3. 公司名称筛选
            if not _select_company_filter(page, company):
                rec["失败原因"] = "筛选区未找到公司名称或选项"
                results[company] = rec
                if progress:
                    progress(idx, len(company_list), {company: rec})
                continue

            # 4. 查询
            if not _js_click(page, "查询"):
                rec["失败原因"] = "未找到查询按钮"
                results[company] = rec
                if progress:
                    progress(idx, len(company_list), {company: rec})
                continue
            time.sleep(4)
            _dismiss(page)
            time.sleep(1)

            # 5. 逐页下载：每页只勾选并下载「可下载」行
            #    平台只接受「操作」列含下载入口的行，全勾会被整体拒绝；
            #    且不能依赖翻页后选中是否保留，故每页各下一次。
            #    另加三道安全网防「翻页未生效 ⇒ 无限重复下载」。
            company_dir.mkdir(parents=True, exist_ok=True)
            prev = state.get(company, {}).get("ids", [])
            ids_all = []            # 跨页所有可下载行编号（判空用）
            downloaded = []         # 实际成功下载的编号（写入增量状态）
            downloaded_ids = set()  # 本次运行已成功下载过的编号（去重守卫）
            fail_msgs = []          # 逐页失败原因
            ok_pages = 0            # 成功下载的页数
            page_no = 1
            prev_fp = None          # 上一页可下载行指纹（防翻页未生效）
            # 翻页上限：优先用总页数，读不到/为 1 时退回保守常量；无论如何不超过 50 圈
            try:
                total_pages = _page_count(page) or 0
            except Exception:
                total_pages = 0
            max_pages = min(total_pages if total_pages > 1 else 50, 50)
            while page_no <= max_pages:
                page_ids = [r.get("函证编号", "") for r in _page_downloadable_rows(page)
                            if r.get("函证编号")]
                fp = tuple(page_ids)
                # 安全网1：本页可下载行与上一页完全相同 ⇒ 翻页未生效，立即停止
                if fp and fp == prev_fp:
                    try:
                        print("[批量下载] 翻页未生效（本页与上一页的可下载行完全相同），"
                              "停止翻页以免重复下载")
                    except Exception:
                        pass
                    break
                prev_fp = fp
                if page_ids:
                    ids_all.extend(page_ids)
                    _check_downloadable_rows(page)
                    time.sleep(0.5)
                    # 安全网2：本页编号本次运行已全部下载过 ⇒ 已绕回来，停止
                    if not any(x not in downloaded_ids for x in page_ids):
                        break
                    # 增量：本页可下载行若全部已下载（历史状态）则不下
                    if any(x not in prev for x in page_ids):
                        zip_path = company_dir / (
                            f"回函附件_{datetime.now():%Y%m%d_%H%M%S}_p{page_no}.zip")
                        ok, msg = _download_batch(page, zip_path)
                        if ok:
                            if _unzip(zip_path, company_dir):
                                rec["解压"] = True
                            downloaded.extend(page_ids)
                            downloaded_ids.update(page_ids)
                            ok_pages += 1
                            rec["ZIP"] = zip_path.name
                        else:
                            fail_msgs.append(f"第{page_no}页下载失败: {msg}")
                if not _has_next_page(page):
                    break
                _next_page(page)
                page_no += 1
                time.sleep(3)
                _dismiss(page)
            if page_no > max_pages:  # 循环因达到上限而退出（非 break）
                try:
                    print(f"[批量下载] 已达到翻页上限({max_pages}页，读到总页数={total_pages})，"
                          "停止翻页以防异常")
                except Exception:
                    pass

            ids_all = list(dict.fromkeys(ids_all))  # 去重保序
            if not ids_all:
                rec["状态"] = "跳过"
                rec["失败原因"] = ("该公司在当前状态下没有可下载的函证"
                                   "（需「操作」列有下载入口，或状态为待验收）")
                results[company] = rec
                if progress:
                    progress(idx, len(company_list), {company: rec})
                continue

            downloaded = list(dict.fromkeys(downloaded))
            if not downloaded:
                # 全部已下载（无新增）→ 跳过；否则是逐页下载全失败
                if not fail_msgs:
                    rec["状态"] = "跳过"
                    rec["失败原因"] = f"已下载({len(prev)}条)，无新增"
                    rec["下载数"] = len(prev)
                else:
                    rec["失败原因"] = "; ".join(fail_msgs)
                results[company] = rec
                if progress:
                    progress(idx, len(company_list), {company: rec})
                continue

            # 6. 汇总结果 + 更新增量状态（只要有任一页成功即记成功，保留已成功页结果）
            rec["状态"] = "成功"
            rec["下载数"] = len(downloaded)
            rec["成功页数"] = ok_pages
            if fail_msgs:
                rec["失败原因"] = "; ".join(fail_msgs)
            state[company] = {"ids": downloaded, "last_download": datetime.now().isoformat()}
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


# --------------------------------------------------------------------------
# API 直连批量下载（替代 DOM 模拟点击，快一个数量级）
# --------------------------------------------------------------------------
def batch_download_by_company_api(company_list: list, progress=None,
                                  root_dir=None, session_file=None,
                                  statuses=None, interval: float = 1.5,
                                  auto_decrypt: bool = True) -> dict:
    """按公司清单批量下载回函附件（API 直连，不碰浏览器）。

    与 batch_download_by_company 同语义，但数据来自平台列表接口 + 下载接口：
      1. 一次 list 接口拉全「可下载」状态（默认待验收 012）的函证；
      2. 客户端按 company_list 用 config.name_matches 归类（平台企业名打码）；
      3. 每家公司把可下载编号批量 POST 给 batchDownLoad，拿到 ZIP 解压归档；
      4. 解压出的 confirm_*.zip 是加密包，可选自动调用国密解密（auto_decrypt）；
      5. 每次运行都重新下载（不做增量去重），解密 PDF 按公司名建文件夹归档。

    statuses: 状态名列表；None 用 config.DOWNLOAD_STATUSES（默认「待验收」）。
    auto_decrypt: True 时对解压出的 confirm_*.zip 自动解密，PDF 存入
                  config.ENCDEC_DECRYPT_DIR/<公司名>/（不影响单独解密功能）。
    返回 {公司名: {状态, 下载数, 解密数, 失败原因}}。
    """
    from core import api, encdec

    if statuses is None:
        statuses = config.DOWNLOAD_STATUSES
    codes = api.status_codes_for(statuses)
    root = Path(root_dir) if root_dir else config.next_dated_path(config.OUTPUT_DIR, "批量下载", ext="")
    root.mkdir(parents=True, exist_ok=True)
    if progress:
        progress(0, len(company_list), f"归档目录：{root}（API 直连）")

    results = {}
    token = api.ensure_token(session_file)

    # 一次拉全可下载状态的函证（列表接口支持 confirmationSysStatus 精确筛选）
    a = api._Api(token)
    letters = []
    for code in codes:
        letters.extend(api.list_all_confirmations(
            session_file=session_file, status=code, page_size=200))
    # 去重（多状态码可能重叠）
    seen, uniq = set(), []
    for x in letters:
        sn = x.get("upstreamEventSerialNo")
        if sn and sn not in seen:
            seen.add(sn)
            uniq.append(x)
    if progress:
        progress(0, len(company_list),
                 f"平台可下载函证 {len(uniq)} 条（状态 {statuses}）")

    for idx, company in enumerate(company_list, 1):
        rec = {"状态": "失败", "下载数": 0, "解密数": 0, "失败原因": ""}
        company_dir = root / _safe_dirname(company)
        try:
            # 客户端按公司名归类（企业名打码，用 name_matches 容错）
            matched = [x for x in uniq if config.name_matches(company, x.get("enterpriseName"))]
            if not matched:
                rec["状态"] = "跳过"
                rec["失败原因"] = "该公司在当前状态下没有可下载的函证"
                results[company] = rec
                if progress:
                    progress(idx, len(company_list), {company: rec})
                continue

            ids = [x.get("upstreamEventSerialNo") for x in matched if x.get("upstreamEventSerialNo")]

            # 批量下载 ZIP（每次都重新下载，不去重）
            company_dir.mkdir(parents=True, exist_ok=True)
            zip_path = company_dir / f"回函附件_{datetime.now():%Y%m%d_%H%M%S}.zip"
            data = api.download_confirmations_zip(ids, session_file=session_file)
            zip_path.write_bytes(data)
            rec["ZIP"] = zip_path.name
            if _unzip(zip_path, company_dir):
                rec["解压"] = True

            # 自动解密：解压出的 confirm_*.zip 是加密包，逐个解密
            # 解密 PDF 按公司名建文件夹归档（ENCDEC_DECRYPT_DIR/<公司名>/）
            if auto_decrypt:
                dec_ok = dec_fail = 0
                dec_out = config.ENCDEC_DECRYPT_DIR / _safe_dirname(company)
                inner_zips = sorted(company_dir.glob("confirm_*.zip"))
                for iz in inner_zips:
                    r = encdec.decrypt_package(iz, out_dir=dec_out)
                    if r["ok"]:
                        dec_ok += 1
                    else:
                        dec_fail += 1
                        if progress:
                            progress(idx, len(company_list),
                                     f"[解密] {iz.name} 失败：{r['error']}")
                rec["解密数"] = dec_ok
                rec["解密目录"] = str(dec_out)
                if dec_fail:
                    rec["失败原因"] = f"解密失败 {dec_fail} 个"
            rec["状态"] = "成功"
            rec["下载数"] = len(ids)
        except Exception as e:
            rec["失败原因"] = f"{type(e).__name__}: {e}"
        results[company] = rec
        if progress:
            progress(idx, len(company_list), {company: rec})
        time.sleep(interval)
    return results