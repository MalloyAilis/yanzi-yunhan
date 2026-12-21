# -*- coding: utf-8 -*-
"""批量删除「待提交」函证。

平台只有单条删除接口 /api/v1/confirm/office/delete，没有批量端点，
所以「批量」= 先校验状态 → 逐条调用 → 汇总结果 + 导出记录。

护栏：
  * 只删 confirmationSysStatus == '010'（待提交(事务所)）的函证。
    删除前会重新拉一次平台实时待提交列表做比对，不在清单里的一律跳过、
    不调删除接口（覆盖已提交/已删除/编号写错的情况）。
  * 删除不可恢复（平台无回收站），GUI 必须先展示预览清单让用户确认。

调用方约定：preview() 先给用户看，确认后再 delete_many()。

两种挑法（GUI 都提供）：
  1. 按项目导出判断表（export_checklist）→ 用户对照内容在最后一列打 √
     → read_checklist 拿回编号 → preview → delete_many。这是主流程。
  2. 直接粘贴函证编号 → preview → delete_many。
"""
import re
from datetime import datetime

from core import api, config, excel_io

PENDING = "010"
DELETE_OUT_DIR = config.OUTPUT_DIR / "删除记录"
RESULT_HEADERS = ["函证编号", "项目名称", "被审计企业", "银行名称", "制作时间", "结果", "说明"]
_EMPTY_ROW = {"项目名称": "", "被审计企业": "", "银行名称": "", "制作时间": ""}


def _norm(letter) -> dict:
    """把平台列表项归一成界面/导出用的固定字段。"""
    return {
        "函证编号": str(letter.get("upstreamEventSerialNo") or ""),
        "项目名称": str(letter.get("projectName") or ""),
        "被审计企业": str(letter.get("enterpriseName") or ""),
        "银行名称": str(letter.get("bankName") or ""),
        "制作时间": str(letter.get("createTime") or ""),
        "状态提示": str(letter.get("confirmationSysStatusName") or ""),
    }


def list_pending(session_file=None) -> list[dict]:
    """拉取平台全部「待提交(事务所)」函证（自动分页），按制作时间倒序。"""
    raw = api.list_all_confirmations(session_file=session_file, status=PENDING)
    rows = []
    for letter in raw:
        # 服务端已按 010 筛过一次，这里再校验一遍状态码，防止接口语义变化
        if str(letter.get("confirmationSysStatus") or "") != PENDING:
            continue
        r = _norm(letter)
        if r["函证编号"]:
            rows.append(r)
    rows.sort(key=lambda r: r["制作时间"] or "", reverse=True)
    return rows


def _day(v) -> str:
    """收成 yyyy-mm-dd 便于字符串比较；空 / 解析失败返回空串（视为不筛选）。"""
    s = str(v or "").strip().replace("/", "-").replace(".", "-")
    if not s:
        return ""
    for fmt, ln in (("%Y-%m-%d", 10), ("%Y%m%d", 8)):
        try:
            return datetime.strptime(s[:ln], fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def filter_pending(rows, project="", enterprise="", bank="", date_from="", date_to="") -> list[dict]:
    """客户端筛选（平台待提交列表已全量拉回，本地过滤即可）。

    - project / bank：包含匹配，不区分大小写
    - enterprise：config.name_matches 容错（平台返回的企业名是打码的）
    - date_from / date_to：按「制作时间」的日期部分做闭区间比较
    """
    project = str(project or "").strip().lower()
    bank = str(bank or "").strip().lower()
    enterprise = str(enterprise or "").strip()
    d_from, d_to = _day(date_from), _day(date_to)
    out = []
    for r in rows:
        if project and project not in r["项目名称"].lower():
            continue
        if bank and bank not in r["银行名称"].lower():
            continue
        if enterprise and not config.name_matches(enterprise, r["被审计企业"]):
            continue
        if d_from or d_to:
            d = _day(r["制作时间"])
            if not d:                       # 没有制作时间，按不命中处理
                continue
            if d_from and d < d_from:
                continue
            if d_to and d > d_to:
                continue
        out.append(r)
    return out


def parse_serials(text) -> list[str]:
    """把粘贴的多行/逗号分隔文本拆成去重编号列表（保持原顺序）。"""
    tokens = re.split(r"[\s,;，；、]+", str(text or "").strip())
    out, seen = [], set()
    for t in tokens:
        t = t.strip().strip("\"'")
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def preview(serials, session_file=None) -> dict:
    """删除前预览：拉平台实时待提交列表，拆成「可删」与「跳过」两部分。

    返回 {"to_delete": [...], "skipped": [{"函证编号","说明"}], "live_count": n}
    """
    live = list_pending(session_file=session_file)
    live_map = {r["函证编号"]: r for r in live}
    to_delete, skipped = [], []
    seen = set()
    for sn in serials or []:
        sn = str(sn or "").strip()
        if not sn or sn in seen:
            continue
        seen.add(sn)
        row = live_map.get(sn)
        if row:
            to_delete.append(row)
        else:
            skipped.append({"函证编号": sn,
                            "说明": "不在待提交清单（可能已提交/已删除/编号有误）"})
    return {"to_delete": to_delete, "skipped": skipped, "live_count": len(live)}


def delete_many(serials, session_file=None, progress=None, log=None) -> list[dict]:
    """逐条删除（仅待提交）。progress(i, total, record) 可选。

    进入前再拉一次实时待提交列表做状态校验；不在其中的编号记「跳过」且不调用删除。
    返回每条结果：{函证编号, 项目名称, 被审计企业, 银行名称, 制作时间, 结果, 说明}
    """
    dropped = list(serials or [])
    live_map = {}
    try:
        live_map = {r["函证编号"]: r for r in list_pending(session_file=session_file)}
    except Exception as e:
        # 拉不到实时列表就无法确认状态，宁可不删
        if log:
            log(f"无法获取待提交列表，已中止删除：{e}")
        return [{"函证编号": str(sn), **_EMPTY_ROW, "结果": "失败",
                 "说明": f"无法校验状态：{e}"} for sn in dropped]

    results = []
    total = len(dropped)
    for i, sn in enumerate(dropped, 1):
        row = live_map.get(sn)
        if row is None:
            rec = {"函证编号": sn, **_EMPTY_ROW, "结果": "跳过",
                   "说明": "不在待提交清单（状态已变化或已被删除）"}
        else:
            base = {k: row.get(k, "") for k in _EMPTY_ROW}
            try:
                api.delete_confirmation(sn, session_file=session_file)
                rec = {"函证编号": sn, **base, "结果": "已删除", "说明": ""}
                if log:
                    log(f"已删除 {sn}")
            except Exception as e:
                rec = {"函证编号": sn, **base, "结果": "失败", "说明": str(e)[:200]}
                if log:
                    log(f"删除失败 {sn}：{e}")
        results.append(rec)
        if progress:
            progress(i, total, rec)
    return results


def export_results(results) -> object:
    """把删除结果写到 output/删除记录/删除记录_YYYYMMDD_NN.xlsx（不覆盖旧文件）。

    返回 Path；无数据或写入失败返回 None。
    """
    if not results:
        return None
    try:
        DELETE_OUT_DIR.mkdir(parents=True, exist_ok=True)
        path = config.next_dated_path(DELETE_OUT_DIR, "删除记录", ".xlsx")
        excel_io.write_result(path, RESULT_HEADERS,
                              [{h: r.get(h, "") for h in RESULT_HEADERS} for r in results])
        return path
    except Exception:
        return None


# ---------- 判断表：导出 → 打√ → 读回 ----------
# 流程：按项目把待提交函证连同「制作时录入的模板参数」导出成 Excel，
# 用户对照内容在最后一列打 √ 保存，再让工具读回这些编号去删。
CHECK_OUT_DIR = config.OUTPUT_DIR / "删除记录"
CHECK_COL = "需要删除（打√）"
CHECKLIST_COLUMNS = [
    "函证编号", "项目名称", "被审计企业", "银行账号", "银行名称", "银行联行号",
    "开户行名称", "银行所在省", "银行所在市", "银行详细地址", "内部备注",
    "询证基准日", "状态", "制作时间", CHECK_COL,
]
# 视为「要删除」的勾选标记（小写比较；√ 等的变体在读取时已归一化）
_YES_MARKS = {"√", "✓", "✔", "☑", "是", "y", "yes", "true", "1", "1.0",
              "删除", "需要删除", "need"}


def _safe_filename(s) -> str:
    """把项目名收成可用作文件名的片段（去掉 Windows 非法字符）。"""
    s = re.sub(r'[\\/:*?"<>|\s]+', "_", str(s or "").strip()).strip("._")
    return s[:40]


def build_checklist_rows(pending_rows) -> list[dict]:
    """把待提交列表和「制作时模板参数」(confirm_registry.json) 合并成判断表行。

    以注册表里的参数为主（那是制作时实际做进平台的 excel 内容），
    缺失的字段回落到平台列表字段。企业名：注册表是全名，列表是打码名。
    """
    try:
        from core import status_manager
        reg = status_manager.load_registry()
    except Exception:
        reg = {}
    out = []
    for p in pending_rows or []:
        sn = str(p.get("函证编号") or "")
        r = reg.get(sn) or {}
        out.append({
            "函证编号": sn,
            "项目名称": str(r.get("项目名称") or p.get("项目名称") or ""),
            "被审计企业": str(r.get("被审计企业") or p.get("被审计企业") or ""),
            "银行账号": str(r.get("银行账号") or ""),
            "银行名称": str(r.get("银行名称") or p.get("银行名称") or ""),
            "银行联行号": str(r.get("银行联行号") or ""),
            "开户行名称": str(r.get("开户行名称") or ""),
            "银行所在省": str(r.get("银行所在省") or ""),
            "银行所在市": str(r.get("银行所在市") or ""),
            "银行详细地址": str(r.get("银行详细地址") or ""),
            "内部备注": str(r.get("内部备注") or ""),
            "询证基准日": str(r.get("询证基准日") or ""),
            "状态": str(p.get("状态提示") or "待提交(事务所)"),
            "制作时间": str(p.get("制作时间") or ""),
            CHECK_COL: "",
        })
    return out


def export_checklist(project="", session_file=None, log=None) -> tuple:
    """按项目导出「待提交函证判断表」。返回 (路径, 行数)。

    project 留空 = 全部待提交。文件名 待删除判断_<项目>_YYYYMMDD_NN.xlsx（不覆盖）。
    """
    pending = list_pending(session_file=session_file)
    if project:
        pending = filter_pending(pending, project=project)
    rows = build_checklist_rows(pending)
    CHECK_OUT_DIR.mkdir(parents=True, exist_ok=True)
    safe = _safe_filename(project) or "全部"
    path = config.next_dated_path(CHECK_OUT_DIR, f"待删除判断_{safe}", ".xlsx")
    excel_io.write_result(path, CHECKLIST_COLUMNS, rows)
    if log:
        log(f"已生成判断表 {path}（{len(rows)} 条待提交）")
    return path, len(rows)


def read_checklist(path) -> dict:
    """读回打过 √ 的判断表。

    返回 {"serials": [...], "total": 行数, "checked": 打√行数,
          "check_col": 勾选列名, "error": 错误文案(有则无 serials), "note": 提示}
    """
    rows = excel_io.read_rows(str(path))
    if not rows:
        return {"serials": [], "total": 0, "error": "表格里没有数据行"}
    headers = [str(h) for h in rows[0].keys()]
    sn_col = next((h for h in headers if "函证编号" in h), "")
    check_col = next((h for h in headers if "删除" in h), "")
    if not sn_col or not check_col:
        return {"serials": [], "total": len(rows),
                "error": "表头缺少「函证编号」或「需要删除（打√）」列，"
                         "请勿改动导出表格的表头。"}
    serials, seen, checked, blank = [], set(), 0, 0
    for r in rows:
        mark = str(r.get(check_col, "") or "").strip()
        mark = mark.replace("\ufe0f", "").replace(" ", "").lower()
        if mark not in _YES_MARKS:
            continue
        checked += 1
        sn = str(r.get(sn_col, "") or "").strip()
        if not sn:
            blank += 1
            continue
        if sn not in seen:
            seen.add(sn)
            serials.append(sn)
    res = {"serials": serials, "total": len(rows), "checked": checked,
           "blank": blank, "check_col": check_col, "sn_col": sn_col,
           "file": str(path)}
    if blank:
        res["note"] = f"有 {blank} 行打了 √ 但函证编号为空，已忽略"
    return res
