# -*- coding: utf-8 -*-
"""函证状态管理：引用「制作函证时的模板参数」，关联平台函证状态，全量聚合输出。

- 制作时把模板行参数 + 函证编号写入注册表 data/confirm_registry.json（编号 → 参数）。
- 刷新：按平台「函证管理」筛选项拉取函证，用函证编号关联制作时参数（缺记录时回落平台详情取参）。
- **生成文件不覆盖**：每次刷新另存新文件 output/函证状态/函证状态_YYYYMMDD_NN.xlsx，
  序号为当天第几个。旧文件一律保留，所以即使本次拉取异常也不会毁掉历史数据。
- **全量聚合**：
    * 不填任何筛选 = 全量刷新，本次结果即权威结果（平台已删除的行同步移除）；
    * 填了筛选     = 只更新命中的行，其余历史行原样保留，新文件仍是完整表。
  （早期版本是「把筛选结果直接覆盖写回固定文件名」，填一次筛选就会把累积数据抹掉。）
- **无需选择模板**：模板参数来自制作时记录。
- 平台侧筛选有限：只认 `upstreamEventSerialNo`（精确值）；项目/银行只有 Id 参数、
  「被审计企业」还会被打码，所以名称类筛选一律放客户端比对（见 `_client_filter`）。
"""
import json
import re
from datetime import datetime

from core import config, excel_io, api

OUT_DIR = config.OUTPUT_DIR / "函证状态"
OUT_PREFIX = "函证状态"
LEGACY_FILE = OUT_DIR / f"{OUT_PREFIX}.xlsx"   # 旧版固定文件名，仅作为历史基线读取
OUT_RE = re.compile(r"^" + OUT_PREFIX + r"_(\d{8})_(\d{2})\.xlsx$")
REGISTRY_FILE = config.DATA_DIR / "confirm_registry.json"

TEMPLATE_COLS = ["银行账号", "被审计企业", "项目名称", "银行名称", "银行联行号",
                 "开户行名称", "银行所在省", "银行所在市", "银行详细地址", "内部备注", "询证基准日"]
STATUS_MAP = {
    "函证编号": "upstreamEventSerialNo",
    "状态": "confirmationSysStatusName",
    "提交人": "applicationorName",
    "提交时间": "applicationTime",
    "回函时间": "feelbackTime",
    "制作时间": "createTime",
    "审核时间": "auditTime",
}
EXTRA_COLS = list(STATUS_MAP.keys()) + ["最后更新", "来源"]
HEADERS = TEMPLATE_COLS + EXTRA_COLS


# ---------- 注册表：函证编号 → 制作时模板参数 ----------
def load_registry() -> dict:
    """返回 {函证编号: {模板参数...}}；兼容旧格式（账号 → {serial}）。"""
    if not REGISTRY_FILE.exists():
        return {}
    try:
        raw = json.loads(REGISTRY_FILE.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}
    out = {}
    for k, v in raw.items():
        if isinstance(v, dict) and ("serial" in v or "函证编号" in v):
            sn = v.get("函证编号") or v.get("serial")
            if not sn:
                continue
            nv = dict(v)
            nv.setdefault("函证编号", sn)
            if "银行账号" not in nv:
                nv["银行账号"] = k  # 旧格式 key=银行账号
            out[sn] = nv
        else:
            out[k] = v
    return out


def save_registry(reg: dict):
    REGISTRY_FILE.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY_FILE.write_text(json.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")


def record_results(results, rows) -> int:
    """制作成功后把「函证编号 → 制作时模板参数」写入注册表。
    results: [{银行账号,状态,失败原因}]；rows: 本次使用的模板行（含银行账号等参数）。"""
    by_acct = {}
    for r in rows or []:
        a = str(r.get("银行账号") or "").strip()
        if a:
            by_acct[a] = r
    reg = load_registry()
    n = 0
    for r in results or []:
        if r.get("状态") != "成功":
            continue
        acct = str(r.get("银行账号") or "").strip()
        sn = str(r.get("失败原因") or "").replace("编号", "").strip()
        if not acct or not sn:
            continue
        params = dict(by_acct.get(acct) or {})
        params["函证编号"] = sn
        params["银行账号"] = acct
        params["记录时间"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        reg[sn] = params
        n += 1
    if n:
        save_registry(reg)
    return n


# ---------- 生成文件的定位（不覆盖的基础） ----------
def latest_output():
    """最近一次生成的状态文件路径；优先新版「前缀_日期_序号」，回落到旧版固定名。"""
    if OUT_DIR.exists():
        cands = []
        for p in OUT_DIR.glob(f"{OUT_PREFIX}_*.xlsx"):
            m = OUT_RE.match(p.name)
            if m:
                cands.append((m.group(1), int(m.group(2)), p))
        if cands:
            cands.sort(key=lambda t: (t[0], t[1]))
            return cands[-1][2]
    return LEGACY_FILE if LEGACY_FILE.exists() else None


def _read_baseline() -> dict:
    """上一份结果的 {键: 行}；键优先函证编号，其次银行账号。"""
    f = latest_output()
    if not f or not f.exists():
        return {}
    try:
        rows = excel_io.read_rows(str(f))
    except Exception:
        return {}
    out = {}
    for r in rows:
        k = str(r.get("函证编号") or r.get("银行账号") or "").strip()
        if k:
            out[k] = r
    return out


def _row_key(row) -> str:
    return str(row.get("函证编号") or row.get("银行账号") or "").strip()


# ---------- 筛选 / 合并 ----------
def _client_filter(row, filters) -> bool:
    """客户端筛选：名称类用包含匹配。

    平台列表接口只支持 projectId / bankId 过滤（没有按名称过滤的参数），
    且「被审计企业」会被打码（示例企业有限公司 → 示例企业***理有限公司），
    所以公司名称用 config.name_matches 做容错比对，其余名称用包含匹配。
    """
    fp = (filters.get("projectName") or "").strip()
    fb = (filters.get("bankName") or "").strip()
    fe = (filters.get("enterpriseName") or "").strip()
    fa = (filters.get("applicationorName") or "").strip()
    fs = (filters.get("statusName") or "").strip()
    if fp and fp not in str(row.get("projectName") or ""):
        return False
    if fb and fb not in str(row.get("bankName") or ""):
        return False
    if fe and not config.name_matches(fe, row.get("enterpriseName")):
        return False
    if fa and fa not in str(row.get("applicationorName") or ""):
        return False
    if fs and fs not in str(row.get("confirmationSysStatusName") or "") \
            and fs != str(row.get("confirmationSysStatus") or ""):
        return False
    return True


def _merge(trow, letter, source) -> dict:
    out = {c: (str(trow.get(c) or "") if trow else "") for c in TEMPLATE_COLS}
    if not trow and letter:
        # 无制作时参数：用平台列表字段尽量补足（脱敏字段原样保留）
        out["项目名称"] = str(letter.get("projectName") or "")
        out["被审计企业"] = str(letter.get("enterpriseName") or "")
        out["银行名称"] = str(letter.get("bankName") or "")
    for col, key in STATUS_MAP.items():
        out[col] = str((letter or {}).get(key) or "")
    out["来源"] = source
    return out


def _merge_rows(baseline, new_rows, authoritative):
    """把本次结果并入基线。

    authoritative=True（未填筛选的全量刷新）：结果即权威，平台已删除的行被移除；
    authoritative=False（填了筛选）：只更新命中的行，其余历史行保留。
    「最后更新」：内容没变则沿用上一份的时间，变了或新行则记为当前时间。
    """
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    result = {} if authoritative else {k: dict(v) for k, v in baseline.items()}
    for r in new_rows:
        k = _row_key(r)
        if not k:
            continue
        o = baseline.get(k)
        if o:
            same = all(str(r.get(c) or "") == str(o.get(c) or "")
                       for c in HEADERS if c != "最后更新")
            r["最后更新"] = (o.get("最后更新") or now) if same else now
        else:
            r["最后更新"] = now
        result[k] = r
    return list(result.values())


# ---------- 刷新入口 ----------
def refresh(filters=None, session_file=None, log=None, progress=None) -> str:
    """按筛选项拉平台函证 → 用编号关联制作时参数 → 全量聚合输出到新文件。无需选择模板。

    filters: {upstreamEventSerialNo, projectName, bankName, enterpriseName,
              applicationorName, statusName}（平台函证管理上方六个筛选项，留空不限制）。
    返回本次生成的文件路径。
    """
    filters = {k: str(v).strip() for k, v in (filters or {}).items() if str(v or "").strip()}

    def _log(m):
        if log:
            log(m)

    # 服务端只传函证编号（精确值，且能大幅缩小拉取量）；
    # 名称类一律客户端比对，避免「服务端查不到 → 命中 0 条」。
    overrides = {}
    if filters.get("upstreamEventSerialNo"):
        overrides["upstreamEventSerialNo"] = filters["upstreamEventSerialNo"]
    client_keys = {k: v for k, v in filters.items() if k != "upstreamEventSerialNo"}
    _log(f"拉取平台函证...（服务端筛选：{overrides or '无'}；客户端筛选：{client_keys or '无'}）")
    letters = api.list_all_confirmations(session_file=session_file, overrides=overrides)
    matched = [l for l in letters if _client_filter(l, filters)]
    if filters:
        _log(f"平台函证 {len(letters)} 条 → 命中筛选 {len(matched)} 条（只更新命中的行，其余历史行保留）")
    else:
        _log(f"平台函证 {len(letters)} 条（未填筛选 = 全量刷新，平台已删除的行会移除）")

    reg = load_registry()
    out = []
    reg_hits = detail_calls = 0
    for i, l in enumerate(matched, 1):
        sn = l.get("upstreamEventSerialNo")
        tp = reg.get(sn)
        if tp:
            reg_hits += 1
            src = "模板(制函记录)"
        else:
            src = "平台历史"
            try:
                tp = api.detail_params(sn, session_file)  # 不引用模板：直接取平台详情参数
                detail_calls += 1
                src = "模板(平台取参)"
            except Exception:
                tp = None
        out.append(_merge(tp, l, src))
        if progress:
            progress(i, len(matched),
                     {"银行账号": (tp or {}).get("银行账号", ""),
                      "状态": src, "失败原因": ""})

    baseline = _read_baseline()
    # 全量刷新才把结果当权威；但若平台返回 0 条，为安全起见不覆盖历史
    # （宁可保留上一份，也不要把已有数据清空——旧文件本身也不会被覆盖）。
    authoritative = (not filters) and bool(out)
    if not filters and not out:
        _log("平台返回 0 条：本次不按全量刷新处理，保留上一份结果（请确认是否已登录/是否有数据）")
    merged = _merge_rows(baseline, out, authoritative=authoritative)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = config.next_dated_path(OUT_DIR, OUT_PREFIX)
    excel_io.write_result(out_path, HEADERS, merged)
    _log(f"已生成 {out_path}（共 {len(merged)} 行；本次命中 {len(out)} 行，"
         f"制函记录 {reg_hits} 条 + 平台取参 {detail_calls} 条）")
    return str(out_path)
