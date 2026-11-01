# -*- coding: utf-8 -*-
"""函证状态管理：引用「制作函证时的模板参数」，关联平台函证状态，全量聚合输出。

- 制作时把模板行参数 + 函证编号写入注册表 data/confirm_registry.json（编号 → 参数）。
- 刷新：按平台「函证管理」筛选项拉取函证，用函证编号关联制作时参数（缺记录时回落平台详情取参）。
- **生成文件不覆盖**：每次刷新另存新文件 output/函证状态/函证状态_YYYYMMDD_NN.xlsx，
  序号为当天第几个。旧文件一律保留，所以即使本次拉取异常也不会毁掉历史数据。
- **导出即本次结果**：
    * 不填任何筛选 = 全量刷新，导出全部（非终态）函证的最新状态；
    * 填了筛选     = 只导出命中的行（不再合并历史全量）。
  （早期版本是「填筛选只更新命中行、其余历史行原样保留」，导致用户按字段筛选时
  导出仍是全量，已改为「填筛选即只导出筛选结果」。）
- **无需选择模板**：模板参数来自制作时记录。
- 筛选：列表接口原生支持 `upstreamEventSerialNo`（编号）、`applicationorName`（提交人）、
  `enterpriseName`（公司名称）三个服务端参数，走服务端精确筛选；项目/银行/状态由列表接口
  返回明文，走客户端包含匹配（见 `_client_filter`）。
"""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from core import config, excel_io, api

OUT_DIR = config.OUTPUT_DIR / "函证状态"
OUT_PREFIX = "函证状态"
LEGACY_FILE = OUT_DIR / f"{OUT_PREFIX}.xlsx"   # 旧版固定文件名，仅作为历史基线读取
OUT_RE = re.compile(r"^" + OUT_PREFIX + r"_(\d{8})_(\d{2})\.xlsx$")
REGISTRY_FILE = config.DATA_DIR / "confirm_registry.json"

# 详情取参并发数（保守值，避免触发平台限流）。
DETAIL_WORKERS = 8

TEMPLATE_COLS = ["银行账号", "被审计企业", "项目名称", "银行名称", "银行联行号",
                 "开户行名称", "银行所在省", "银行所在市", "银行详细地址", "内部备注", "询证基准日"]
# 列表接口 /confirm/office/list 实际返回的状态类字段（抓包核实）。
# 注意：列表接口**不返回**「提交人/提交时间/回函时间/审核时间」（这些只在详情/流转接口里），
# 之前把它们映射进来导致导出恒为空列，已移除，避免误导。
STATUS_MAP = {
    "函证编号": "upstreamEventSerialNo",
    "状态": "confirmationSysStatusName",
    "制作时间": "createTime",
    "模板格式": "templateTypeName",
    "社会信用代码": "socialCreditCode",
    "渠道": "channelCnName",
}
EXTRA_COLS = list(STATUS_MAP.keys()) + ["最后更新", "来源"]
HEADERS = TEMPLATE_COLS + EXTRA_COLS

# 终态状态码：这些状态的函证已「死」（不可逆、参数无意义），
# 跳过详情取参，且**不导出**（用户确认：验收超期/平台校验不通过/参数校验不通过/
# 转发失败/已撤销/已退回/授权超期/制函失败）。
# 用状态码匹配（confirmationSysStatus），因为「平台校验不通过」与「参数校验不通过」
# 共用 1001、「已撤销」与「已退回」共用 1010，按码跳最稳。
TERMINAL_STATUS_CODES = {"0122", "1001", "0002", "1010", "1012", "1051"}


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
    results: [{银行账号,状态,失败原因,函证编号?}]；rows: 本次使用的模板行（含银行账号等参数）。
    函证编号优先取结果里的 `函证编号` 字段（API 直连会返回），
    否则回落到从「失败原因」文本里反解（兼容浏览器模拟路径）。"""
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
        sn = str(r.get("函证编号") or "").strip()
        if not sn:
            # 兼容：结果无「函证编号」字段时，从失败原因文本反解（格式「编号 SN」）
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

    注意：`applicationorName`（提交人）列表接口**不返回**，已在服务端筛选
    （见 refresh 的 SERVER_KEYS），此处不重复比对，否则会因字段恒空而误杀。
    `enterpriseName` 列表返回的是打码名，用 config.name_matches 做容错比对；
    项目/银行/状态列表返回明文，用包含匹配。
    """
    fp = (filters.get("projectName") or "").strip()
    fb = (filters.get("bankName") or "").strip()
    fe = (filters.get("enterpriseName") or "").strip()
    fs = (filters.get("statusName") or "").strip()
    if fp and fp not in str(row.get("projectName") or ""):
        return False
    if fb and fb not in str(row.get("bankName") or ""):
        return False
    if fe and not config.name_matches(fe, row.get("enterpriseName")):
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
    """给本次结果补「最后更新」时间戳。

    - 内容与上一份一致 → 沿用上次的「最后更新」时间；
    - 内容变化或新增 → 记为当前时间。
    （填筛选与否都只导出本次命中的行，不再合并历史全量。）
    """
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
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
    return new_rows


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

    # 服务端筛选：列表接口 /confirm/office/list 原生支持的参数。
    # - upstreamEventSerialNo：函证编号（精确值）
    # - applicationorName：提交人（服务端按姓名筛选）
    # - enterpriseName：被审计企业（服务端用全名查，返回时仍打码）
    # 这三个字段列表接口响应**不返回**（提交人）或返回打码名（企业），
    # 客户端比对会失效，所以必须走服务端。其余（项目/银行/状态）列表接口返回明文，走客户端包含匹配。
    SERVER_KEYS = ("upstreamEventSerialNo", "applicationorName", "enterpriseName")
    overrides = {k: filters[k] for k in SERVER_KEYS if filters.get(k)}
    client_keys = {k: v for k, v in filters.items() if k not in SERVER_KEYS}
    _log(f"拉取平台函证...（服务端筛选：{overrides or '无'}；客户端筛选：{client_keys or '无'}）")
    letters = api.list_all_confirmations(session_file=session_file, overrides=overrides)
    matched = [l for l in letters if _client_filter(l, filters)]

    # 终态函证（已死状态）直接剔除：不调详情取参、不导出。
    kept, skipped = [], []
    for l in matched:
        code = str(l.get("confirmationSysStatus") or "")
        if code in TERMINAL_STATUS_CODES:
            skipped.append(l)
        else:
            kept.append(l)
    matched = kept
    if skipped:
        _log(f"跳过终态函证 {len(skipped)} 条（验收超期/校验不通过/转发失败/已撤销/已退回/"
             f"授权超期/制函失败，不取参、不导出）")

    if filters:
        _log(f"平台函证 {len(letters)} 条 → 命中筛选 {len(matched)} 条（只更新命中的行，其余历史行保留）")
    else:
        _log(f"平台函证 {len(letters)} 条（未填筛选 = 全量刷新，平台已删除的行会移除）")

    reg = load_registry()
    out = []
    reg_hits = detail_calls = detail_fails = 0

    # 第一步：先收集「注册表未命中」的函证编号，并发拉详情（带重试）。
    # 命中注册表的直接走本地参数，无需网络。
    missing = [(l.get("upstreamEventSerialNo"), l) for l in matched
               if l.get("upstreamEventSerialNo") not in reg]

    def _fetch_detail(sn):
        """并发单元：详情取参，失败重试 1 次；仍失败返回 None。"""
        for attempt in range(2):
            try:
                return api.detail_params(sn, session_file)
            except Exception:
                if attempt == 0:
                    continue
        return None

    detail_by_sn = {}
    if missing:
        with ThreadPoolExecutor(max_workers=DETAIL_WORKERS) as ex:
            for (sn, _l), tp in zip(missing, ex.map(_fetch_detail, [s for s, _ in missing])):
                detail_by_sn[sn] = tp

    # 第二步：组装结果；详情成功即回写注册表（增量缓存，下次直接命中）。
    for i, l in enumerate(matched, 1):
        sn = l.get("upstreamEventSerialNo")
        tp = reg.get(sn)
        if tp is not None:
            reg_hits += 1
            src = "模板(制函记录)"
        elif sn in detail_by_sn and detail_by_sn[sn] is not None:
            tp = detail_by_sn[sn]
            detail_calls += 1
            src = "模板(平台取参)"
            reg[sn] = dict(tp)          # 回写注册表：下次刷新命中，不再调详情
            reg[sn]["函证编号"] = sn
        else:
            tp = None
            detail_fails += 1
            src = "平台历史"
        out.append(_merge(tp, l, src))
        if progress:
            progress(i, len(matched),
                     {"银行账号": (tp or {}).get("银行账号", ""),
                      "状态": src, "失败原因": ""})

    # 详情有回写时持久化注册表（并发取参的结果一并落盘）。
    if detail_calls:
        try:
            save_registry(reg)
        except Exception:
            pass

    # 本次只导出命中的行（填筛选=只导出筛选结果；不填筛选=全量）。
    # 「最后更新」沿用上一份相同内容的时间戳。
    baseline = _read_baseline()
    if not filters and not out:
        _log("平台返回 0 条：本次未生成结果（请确认是否已登录/是否有数据）")
    merged = _merge_rows(baseline, out, authoritative=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = config.next_dated_path(OUT_DIR, OUT_PREFIX)
    excel_io.write_result(out_path, HEADERS, merged)
    _log(f"已生成 {out_path}（共 {len(merged)} 行；本次命中 {len(out)} 行，"
         f"制函记录 {reg_hits} 条 + 平台取参 {detail_calls} 条"
         f"{'；⚠️ 详情取参失败 ' + str(detail_fails) + ' 条' if detail_fails else ''}）")
    if detail_fails:
        _log(f"警告：有 {detail_fails} 条函证的平台参数未抓全（详情接口失败），"
             f"这些行已导出但模板参数为空，请稍后重试或检查网络/会话")
    return str(out_path)
