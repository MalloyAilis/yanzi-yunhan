# -*- coding: utf-8 -*-
"""平台 API 层（L3 直连）：跳过 DOM 自动化，直接调 batchApply 等接口。
设计: docs/ARCHITECTURE.md（板块七 批量制函，API 路径）。
职责: 读 token → 解析 projectId/enterpriseId/bankId/cnaps/省市 → SM4 加密账号 →
      POST /api/v1/confirm/office/batchApply。仅保存待提交(confirmationSysStatus=010)，
      绝不提交（与 UI 安全边界一致）。
回调: progress(i, total, {银行账号,状态,失败原因}) 逐条；log(msg) 过程步骤。
"""
import json
import time
import random
import urllib.request
import urllib.error
import urllib.parse
from datetime import datetime
from pathlib import Path

from core import config, browser
from core.sm4 import sm4_ecb_encrypt_hex, sm4_ecb_decrypt_hex

# 前端 sm-crypto 的 SM4 密钥（见 config.SM4_KEY 注释；已验证逐字节一致）
SM4_KEY = config.SM4_KEY
BATCH_SIZE = 20  # 平台单次批量上限（与 UI 一致）


class ApiError(RuntimeError):
    """API 路径系统性失败（尚未产生任何成功记录），调用方可据此回退浏览器模式。"""


def read_token(session_file=None) -> str | None:
    """从会话文件读取 localStorage 的 token。"""
    path = Path(session_file) if session_file else config.SESSION_FILE
    if not path.exists():
        return None
    d = json.loads(path.read_text(encoding='utf-8'))
    for o in d.get('origins', []) or []:
        for x in o.get('localStorage', []) or []:
            if x.get('name') == 'token':
                return x.get('value')
    return None


def _save_token(session_file, new_token):
    """把新 token 写回会话文件的 localStorage。"""
    path = Path(session_file) if session_file else config.SESSION_FILE
    try:
        d = json.loads(path.read_text(encoding='utf-8'))
    except Exception:
        return
    changed = False
    for o in d.get('origins', []) or []:
        for x in o.get('localStorage', []) or []:
            if x.get('name') == 'token':
                x['value'] = new_token
                changed = True
    if changed:
        path.write_text(json.dumps(d, ensure_ascii=False), encoding='utf-8')


def _post_refresh(tok):
    """POST /api/v1/token/refresh。返回 (新token or None, 失败原因 or None)。

    注意：平台续期失败时**仍然返回 HTTP 200**，只是响应头里没有 Authorization，
    真实原因在 body 的 head 里。实测例子（returnCode=20106）：
        「您的账户在另一台设备登录，请确认是否为本人登录…」
    —— 平台是单设备登录，在别处登录会让旧会话作废，此后续期一律被拒。
    所以不能只看状态码，必须把 body 的原因读出来，否则用户只看到一句
    无用的「自动续期失败」，无法判断该做什么。
    """
    req = urllib.request.Request(config.SITE + '/api/v1/token/refresh',
                                 data=b'', method='POST')
    req.add_header('Authorization', tok)
    req.add_header('Content-Type', 'application/json;charset=UTF-8')
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            new = r.headers.get('Authorization')
            body = r.read()
    except Exception as e:
        return None, f'{type(e).__name__}: {e}'
    if new and new != tok:
        return new, None
    reason = None
    try:
        head = (json.loads(body.decode('utf-8', 'replace')) or {}).get('head') or {}
        msg = str(head.get('returnMessage') or '').strip()
        code = str(head.get('returnCode') or '').strip()
        if msg:
            reason = f'{msg}（returnCode={code}）' if code else msg
        elif code:
            reason = f'returnCode={code}'
    except Exception:
        pass
    return None, reason or '服务端未返回新 token'


def refresh_token(session_file=None, log=None) -> str | None:
    """POST /api/v1/token/refresh 续期（即使当前 token 已过期也可刷新）。
    新 token 在响应头 Authorization；成功则写回会话文件并返回，失败返回 None。
    传 log 可拿到失败的真实原因（如平台单设备登录导致旧会话作废）。"""
    tok = read_token(session_file)
    if not tok:
        return None
    new, reason = _post_refresh(tok)
    if new:
        _save_token(session_file, new)
        return new
    if log:
        log(f'自动续期被拒：{reason}')
    return None


def ensure_token(session_file=None, log=None) -> str:
    """确保可用 token：会话有效则直接用；无效/过期时自动续期（过期 token 也可刷新）。
    续期失败时把平台真实原因带进错误信息；并兜底再读一次会话文件
    （续期期间其它进程，如 GUI 刚登录，可能已写入新的有效 token）。"""
    tok = read_token(session_file)
    if not tok:
        raise RuntimeError('未找到登录 token，请先在界面右上角点「登录」')
    st = browser.session_status(session_file)
    if st.get('status') == 'valid':
        return tok
    new, reason = _post_refresh(tok)
    if new:
        _save_token(session_file, new)
        if log:
            log('登录已自动续期（token 刷新成功）')
        return new
    again = read_token(session_file)
    if again and again != tok and browser.session_status(session_file).get('status') == 'valid':
        return again
    if log:
        log(f'自动续期被拒：{reason}')
    raise RuntimeError(f'登录已失效且无法自动续期（{reason or "未知原因"}），请重新登录')


def logout(session_file=None) -> bool:
    """尽力而为的服务端登出（POST /api/logout/v1）；失败忽略。
    本地会话文件的清理由调用方（session.clear_session）执行。"""
    tok = read_token(session_file)
    if not tok:
        return False
    try:
        req = urllib.request.Request(config.SITE + '/api/logout/v1', data=b'{}', method='POST')
        req.add_header('Authorization', tok)
        req.add_header('Content-Type', 'application/json;charset=UTF-8')
        with urllib.request.urlopen(req, timeout=10) as r:
            r.read()
        return True
    except Exception:
        return False


class _Api:
    """HTTP 客户端 + ID 解析缓存。"""
    def __init__(self, token, log=None):
        self.token = token
        self.log = log or (lambda m: None)
        self._proj = None
        self._bank = None
        self._prov = None
        self._ent = {}
        self._cnaps = {}
        self._binfo = {}
        self._cnaps_all = {}

    def _check_session(self, obj):
        """统一识别「会话已被服务端判死」的返回，抛错而不是静默当成空结果。

        背景：本地 session_status 看的是 JWT 到期时间，可能仍显示 valid，
        而服务端已经超时。此时列表接口会返回
        {"head":{"returnMessage":"登录超时，请重新登录","returnCode":"10122"}}。
        若不校验，上游会把「登录超时」当成「查到 0 条」，静默产出空表。

        只对会话类失败抛错；其它非成功码原样返回，交给各自的逐条处理逻辑
        （制函/写入等接口需要按行判断成功失败）。
        """
        head = (obj or {}).get('head') or {}
        code = str(head.get('returnCode') or '')
        rtype = str(head.get('returnType') or '')
        if code == '00000' or rtype == '0':
            return obj
        msg = str(head.get('returnMessage') or '')
        if code == '10122' or ('登录' in msg and ('超时' in msg or '失效' in msg or '重新登录' in msg)):
            raise ApiError(f'{msg or "登录已失效"}（returnCode={code or "-"}），请重新登录')
        return obj

    def _get(self, path):
        req = urllib.request.Request(config.SITE + path, method='GET')
        req.add_header('Authorization', self.token)
        with urllib.request.urlopen(req, timeout=60) as r:
            return self._check_session(json.loads(r.read().decode('utf-8')))

    def _post(self, path, body):
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        req = urllib.request.Request(config.SITE + path, data=data, method='POST')
        req.add_header('Authorization', self.token)
        req.add_header('Content-Type', 'application/json;charset=UTF-8')
        with urllib.request.urlopen(req, timeout=60) as r:
            return self._check_session(json.loads(r.read().decode('utf-8')))

    def project(self, name):
        if self._proj is None:
            self.log('解析项目列表...')
            self._proj = {x['projectName']: x['projectId']
                          for x in self._get('/api/v1/project/getDropDown?')['bizContent']}
            self.log(f'项目 {len(self._proj)} 个')
        return self._proj.get(name)

    def enterprise(self, name, project_id):
        k = (name, project_id)
        if k not in self._ent:
            self.log(f'查询企业「{name}」...')
            q = urllib.parse.urlencode({'enterpriseName': name, 'socialCreditCode': '',
                                        'projectId': project_id, 'limit': 10,
                                        'currentPage': 1, 'modeSwitch': 1})
            lst = self._get('/api/v1/accountingSystem/selectCompany?' + q)['bizContent']['list']
            hit = next((x for x in lst if x['enterpriseName'] == name), lst[0] if lst else None)
            self._ent[k] = hit['enterpriseId'] if hit else None
        return self._ent[k]

    def bank(self, name):
        if self._bank is None:
            self.log('解析银行列表...')
            self._bank = {x['bankName']: x['bankId'] for x in self._get(
                '/api/v1/bankSystem/getBankListWithRule?isHandleBankType=1&template=2')['bizContent']}
            self.log(f'银行 {len(self._bank)} 家')
        return self._bank.get(name)

    def cnaps(self, bank_id):
        if bank_id not in self._cnaps:
            self.log(f'查询联行号 bankId={bank_id}...')
            lst = self._get('/api/v1/cnapsManage/getCnaps?limit=20&currentPage=1'
                            '&organizationName=&bankId=' + bank_id)['bizContent']['list']
            self._cnaps[bank_id] = lst[0]['cnaps'] if lst else None
        return self._cnaps[bank_id]

    def bank_detail(self, content_id):
        q = urllib.parse.urlencode({'contentId': content_id, 'businessType': 0})
        return self._get('/api/v1/openInfo/bankInfo/detail?' + q).get('bizContent', {}) or {}

    def cnaps_list(self, bank_id, page_size=500):
        """某银行的全部联行号条目（分页取全）。"""
        if bank_id not in self._cnaps_all:
            out, page = [], 1
            while page <= 100:
                q = urllib.parse.urlencode({'limit': page_size, 'currentPage': page,
                                            'organizationName': '', 'bankId': bank_id})
                bc = self._get('/api/v1/cnapsManage/getCnaps?' + q).get('bizContent', {}) or {}
                lst = bc.get('list') or []
                out.extend(lst)
                if not lst or len(lst) < page_size:
                    break
                page += 1
            self._cnaps_all[bank_id] = out
        return self._cnaps_all[bank_id]

    def bank_prov_city(self, cnaps):
        """联行号 → (省, 市)。联行号为空视为调用方错误：明确报错，不静默放空。
        （历史坑：此处曾 '...' + None 抛 TypeError，导致整表逐条失败且原因难懂）"""
        if not cnaps:
            raise ValueError('联行号为空，无法解析银行所在省市')
        if cnaps not in self._binfo:
            q = urllib.parse.urlencode({'cnaps': cnaps})
            bc = self._get('/api/v1/confirm/office/getBankInfo?' + q).get('bizContent', {}) or {}
            self._binfo[cnaps] = (bc.get('addressProvince', ''), bc.get('addressCity', ''))
        return self._binfo[cnaps]

    def province_code(self, name):
        if self._prov is None:
            self.log('解析省份字典...')
            lst = self._get('/api/v1/system/dictionary/province?dictType=14'
                            '&dictTypeName=province')['bizContent']['list']
            self._prov = {x['paramName']: x['paramId'] for x in lst}
        return self._prov.get(name)

    def city_code(self, prov_code, name):
        if prov_code is None:
            return None
        q = urllib.parse.urlencode({'dictType': 15, 'dictTypeName': 'city', 'paramPId': prov_code})
        lst = self._get('/api/v1/system/dictionary/cityOrCountry?' + q)['bizContent']['list']
        return next((x['paramId'] for x in lst if x['paramName'] == name), None)


def _items(begin, end):
    """询证信息全选：16 类（begin/end 为询证日期区间）。"""
    year = str(end or begin or '')[:4]
    types = ['1', '2', '3', '4', '5', '61', '62', '7', '8', '9',
             '10', '11', '12', '13', '14', '99']
    out = []
    for t in types:
        if t == '3':
            out.append({'confirmationType': t, 'confirmationBeginDate': f'{year}-01-01',
                        'confirmationEndDate': end})
        elif t == '14':
            out.append({'confirmationType': t, 'confirmationBeginDate': begin,
                        'confirmationEndDate': end, 'notes': ''})
        else:
            out.append({'confirmationType': t, 'confirmationBeginDate': begin,
                        'confirmationEndDate': end})
    return out


def _build_item(api: _Api, row, begin=None, end=None):
    pname = str(row.get('项目名称') or '').strip()
    ename = str(row.get('被审计企业') or '').strip()
    bname = str(row.get('银行名称') or '').strip()
    project_id = api.project(pname)
    if not project_id:
        raise ValueError(f'项目不存在: {pname}')
    eid = api.enterprise(ename, project_id)
    if not eid:
        raise ValueError(f'企业不存在: {ename}')
    bank_id = api.bank(bname)
    if not bank_id:
        raise ValueError(f'银行不存在: {bname}')
    # 联行号：表格填了就用表格的；没填则按银行名称自动拉取；
    # 两者都拿不到 → **明确报错**（不可静默放空，否则会组装出缺项条目被平台拒）
    cnaps = str(row.get('银行联行号') or '').strip()
    if not cnaps:
        cnaps = str(api.cnaps(bank_id) or '').strip()
    if not cnaps:
        raise ValueError(
            f'无法确定银行联行号：表格未填，且平台按银行「{bname}」查不到联行号；'
            f'请在表格中填写「银行联行号」后重试')
    prov = api.province_code(str(row.get('银行所在省') or '').strip())
    city = api.city_code(prov, str(row.get('银行所在市') or '').strip())
    if not prov:
        prov, city = api.bank_prov_city(cnaps)
    account = str(row.get('银行账号') or '').strip()
    base = str(row.get('询证基准日') or '')
    b, e = begin or base, end or base  # 逐条制函传区间；批量制函 begin=end=基准日
    return {
        'enterpriseId': eid, 'enterpriseName': ename, 'projectId': project_id,
        'authPayAccount': '#ENC#' + sm4_ecb_encrypt_hex(account, SM4_KEY),
        'bankId': bank_id, 'bankOrgId': '',
        'confirmationBeginDate': b, 'confirmationEndDate': e,
        'addressProvince': prov or '', 'addressCity': city or '',
        'addressDetail': str(row.get('银行详细地址') or ''),
        'afRemark': str(row.get('内部备注') or ''), 'cnaps': cnaps or '', 'bankChannel': 0,
        'confirmationAccountName': bname,
        'depositBank': str(row.get('开户行名称') or ''),
        'list': _items(b, e),
    }


def _common_body(common):
    return {
        'feelbackAddress': str(common.get('回函地址') or ''),
        'feelbackContacts': str(common.get('回函联系人') or ''),
        'feelbackPhone': str(common.get('回函电话') or ''),
        'feelbackFax': str(common.get('回函传真') or ''),
        'feelbackEmail': str(common.get('回函电子邮箱') or ''),
        'feelbackPostcode': str(common.get('回函邮编') or ''),
        'operatorDuties': str(common.get('会计师事务所经办人职务') or ''),
        'operatorPhone': str(common.get('会计师事务所经办人电话') or ''),
        'operator': str(common.get('会计师事务所经办人姓名') or ''),
        'confirmationSysStatus': '010',
    }


def _list_page(a, status, page, limit=100, overrides=None):
    params = {
        'upstreamEventSerialNo': '', 'projectId': '', 'bankId': '', 'contact': '',
        'templateType': '', 'applicationorName': '', 'confirmationSysStatus': status,
        'submitStartTime': '', 'submitEndTime': '', 'firmReviewUserName': '',
        'auditStartTime': '', 'auditEndTime': '', 'replayStartTime': '', 'replayEndTime': '',
        'enterpriseName': '', 'limit': limit, 'currentPage': page, 'configType': 0}
    if overrides:
        params.update({k: v for k, v in overrides.items() if v})
    q = urllib.parse.urlencode(params)
    return a._get('/api/v1/confirm/office/list?' + q).get('bizContent', {}) or {}


def list_confirmations(session_file=None, status='010', limit=200) -> list:
    """查询函证列表首页（默认待提交 010）。返回 bizContent.list。"""
    token = ensure_token(session_file)
    a = _Api(token)
    return _list_page(a, status, 1, limit).get('list', []) or []


def list_all_confirmations(session_file=None, status='', page_size=100, overrides=None) -> list:
    """拉取全部函证（自动分页；status='' 全部状态；overrides 为服务端筛选覆盖项）。

    分页终止策略（防漏页）：
    - 优先用 `count`（总数）判断：累计 >= count 即停；
    - count 缺失时退回「本页条数 < page_size」判断；
    - 单页请求失败自动重试 1 次，仍失败则抛异常（不静默漏页）。
    """
    token = ensure_token(session_file)
    a = _Api(token)
    out, page = [], 1
    while page <= 500:
        bc = _list_page(a, status, page, page_size, overrides)
        lst = bc.get('list', []) or []
        out.extend(lst)
        count = bc.get('count') or 0
        if not lst:
            # 本页为空：正常是「已到末尾」，但也可能是翻页越界。
            # 若 count 明确表示还没拉够，重试一次该页；仍空则视为到底。
            if count and len(out) < count and page < 500:
                bc = _list_page(a, status, page, page_size, overrides)
                lst = bc.get('list', []) or []
                if lst:
                    out.extend(lst)
                else:
                    break
            else:
                break
        if (count and len(out) >= count) or len(lst) < page_size:
            break
        page += 1
    return out


def list_bank_info(session_file=None, page_size=100) -> list:
    """全部银行信息（openInfo/bankInfo/list 分页）。返回原始 list[dict]。"""
    token = ensure_token(session_file)
    a = _Api(token)
    out, page = [], 1
    while page <= 200:
        q = urllib.parse.urlencode({'currentPage': page, 'limit': page_size, 'roleId': 20,
                                    'beginTime': '', 'endTime': '', 'bankId': '', 'bankName': '',
                                    'bankType': '', 'isHandleBusinessRule': 1})
        bc = a._get('/api/v1/openInfo/bankInfo/list?' + q).get('bizContent', {}) or {}
        lst = bc.get('list') or []
        out.extend(lst)
        total = bc.get('total') or 0
        if not lst or (total and len(out) >= total) or len(lst) < page_size:
            break
        page += 1
    return out


def bank_info_detail(content_id, session_file=None) -> dict:
    """银行信息详情（含业务规则原文 contentText，为 base64(URL 编码 HTML)）。"""
    if not content_id:
        return {}
    token = ensure_token(session_file)
    a = _Api(token)
    q = urllib.parse.urlencode({'contentId': content_id, 'businessType': 0})
    return (a._get('/api/v1/openInfo/bankInfo/detail?' + q).get('bizContent') or {})


def confirmation_detail(serial, session_file=None) -> dict:
    """按函证编号取详情，返回 bizContent.ecspConfirmationApplicationInfo（含账号密文等）。"""
    token = ensure_token(session_file)
    a = _Api(token)
    q = urllib.parse.urlencode({'upstreamEventSerialNo': serial})
    d = a._get('/api/v1/confirm/office/detailBS?' + q)
    if d.get('head', {}).get('returnCode') != '00000':
        raise RuntimeError(d.get('head', {}).get('returnMessage', '详情查询失败'))
    return ((d.get('bizContent') or {}).get('ecspConfirmationApplicationInfo') or {})


def detail_account(serial, session_file=None) -> str | None:
    """取函证对应银行账号（SM4 解密）。"""
    info = confirmation_detail(serial, session_file)
    enc = info.get('authPayAccount') or ''
    if enc.startswith('#ENC#'):
        try:
            return sm4_ecb_decrypt_hex(enc[5:], SM4_KEY)
        except Exception:
            return None
    return enc or None


def detail_params(serial, session_file=None) -> dict:
    """从详情接口取"模板参数"（账号解密 + 企业/项目/银行/联行号/开户行/省市/地址/备注/基准日）。"""
    info = confirmation_detail(serial, session_file)
    enc = info.get('authPayAccount') or ''
    acct = ''
    if enc.startswith('#ENC#'):
        try:
            acct = sm4_ecb_decrypt_hex(enc[5:], SM4_KEY)
        except Exception:
            acct = ''
    else:
        acct = enc
    return {
        '银行账号': acct,
        '被审计企业': info.get('enterpriseName') or '',
        '项目名称': info.get('projectName') or '',
        '银行名称': info.get('bankName') or '',
        '银行联行号': info.get('cnaps') or '',
        '开户行名称': info.get('depositBank') or '',
        '银行所在省': info.get('addressProvince') or '',
        '银行所在市': info.get('addressCity') or '',
        '银行详细地址': info.get('addressDetail') or '',
        '内部备注': info.get('afRemark') or '',
        '询证基准日': info.get('confirmationBeginDate') or '',
    }


def delete_confirmation(serial, session_file=None) -> str:
    """删除单条函证（按 upstreamEventSerialNo）。仅对可删除状态（如待提交 010）有效。"""
    if not serial:
        raise ValueError('缺少 upstreamEventSerialNo')
    token = ensure_token(session_file)
    a = _Api(token)
    resp = a._post('/api/v1/confirm/office/delete', {'upstreamEventSerialNo': serial})
    head = resp.get('head', {})
    if head.get('returnCode') == '00000' or head.get('returnType') == '0':
        return serial
    raise RuntimeError(head.get('returnMessage', '删除失败'))


_PROBE_COMMON = {
    '回函地址': '试写自检地址', '回函联系人': '试写自检', '回函电话': '13800000000',
    '回函传真': '13800000000', '回函电子邮箱': 'probe@test.com', '回函邮编': '100000',
    '会计师事务所经办人姓名': '试写自检', '会计师事务所经办人职务': '试写自检',
    '会计师事务所经办人电话': '13800000000',
}


def probe_write(session_file=None) -> tuple:
    """试写探针：提交 1 条测试函证并立即删除，验证"能否正常写入 API"。
    优先复用注册表最近一条的真实模板参数（保证数据有效）；否则用平台现有数据合成。
    返回 (成功: bool, 说明: str)。"""
    token = ensure_token(session_file)
    a = _Api(token)

    row = None
    try:
        from core import status_manager
        reg = status_manager.load_registry()
        if reg:
            latest = max(reg.values(), key=lambda v: str(v.get('记录时间') or ''))
            row = dict(latest)
    except Exception:
        row = None
    if row is None:
        projects = a._get('/api/v1/project/getDropDown?').get('bizContent') or []
        p = next((x for x in projects if x.get('projectName')), None)
        if not p:
            return False, '无可用项目，无法试写'
        q = urllib.parse.urlencode({'enterpriseName': '', 'socialCreditCode': '',
                                    'projectId': p['projectId'], 'limit': 10,
                                    'currentPage': 1, 'modeSwitch': 1})
        lst = a._get('/api/v1/accountingSystem/selectCompany?' + q).get('bizContent', {}).get('list') or []
        if not lst:
            return False, '该项目下无可用企业，无法试写'
        banks = a._get('/api/v1/bankSystem/getBankListWithRule?isHandleBankType=1&template=2').get('bizContent') or []
        # 挑一家平台能查到联行号的银行：否则试写会因缺联行号被拒，误报"写入异常"
        b, cn = None, ''
        for x in banks:
            if not x.get('bankName'):
                continue
            try:
                c = str(a.cnaps(x.get('bankId')) or '').strip()
            except Exception:
                c = ''
            if c:
                b, cn = x, c
                break
        if b is None:
            return False, '平台银行列表中均查不到联行号，无法试写'
        pv, ct = ('', '')
        if cn:
            try:
                pv, ct = a.bank_prov_city(cn)
            except Exception:
                pv, ct = ('', '')
        row = {'项目名称': p['projectName'], '被审计企业': lst[0]['enterpriseName'],
               '银行名称': b['bankName'], '开户行名称': b['bankName'],
               '银行联行号': cn, '银行所在省': pv, '银行所在市': ct,
               '银行详细地址': '试写自检地址', '询证基准日': datetime.now().strftime('%Y-%m-%d')}

    row = dict(row)
    row['银行账号'] = '9' + ''.join(random.choice('0123456789') for _ in range(15))
    try:
        item = _build_item(a, row)
    except Exception as e:
        return False, f'组装试写数据失败：{e}'
    body = _common_body(_PROBE_COMMON)
    body['applyItemVoList'] = [item]
    try:
        resp = a._post('/api/v1/confirm/office/batchApply', body)
    except Exception as e:
        return False, f'写入请求异常：{type(e).__name__}: {e}'
    head = resp.get('head', {})
    if head.get('returnCode') != '00000':
        return False, f"写入被拒：{head.get('returnMessage', '未知')}"
    serials = (resp.get('bizContent') or {}).get('upstreamEventSerialNo') or []
    sn = serials[0] if serials else ''
    if sn:
        try:
            delete_confirmation(sn, session_file)
        except Exception as e:
            return True, f"写入成功，但清理失败({e})，编号 {sn}"
    return True, f"写入正常（已试写并删除 {sn}）"


def batch_make(rows, common, session_file=None, progress=None, log=None) -> list:
    """整批批量制函（API 直连）。返回 list[{银行账号,状态,失败原因}]。
    progress(i, total, result) 逐条回调；log(msg) 过程步骤。仅保存待提交，不提交。
    容错：整批被服务端拒绝时改为逐条提交，把"过不去"的条目剔除并记录，其余继续。"""
    token = ensure_token(session_file, log)
    a = _Api(token, log)
    results = []
    total = len(rows)
    if log:
        log(f'API 直连模式，共 {total} 条，每批 ≤{BATCH_SIZE}')

    def emit(idx, k, ok, reason, serial=''):
        r = {'银行账号': k, '状态': '成功' if ok else '失败', '失败原因': reason}
        if serial:
            r['函证编号'] = serial
        results.append(r)
        if progress:
            progress(idx, total, r)
        return r

    def submit_single(item, k, idx):
        body = _common_body(common)
        body['applyItemVoList'] = [item]
        try:
            resp = a._post('/api/v1/confirm/office/batchApply', body)
            head = resp.get('head', {})
            if head.get('returnCode') == '00000':
                sn = ((resp.get('bizContent') or {}).get('upstreamEventSerialNo') or [''])[0]
                emit(idx, k, True, f'编号 {sn}', sn)
                if log:
                    log(f'  {k} → {sn}')
                return True
            emit(idx, k, False, head.get('returnMessage', '未知'))
        except Exception as e:
            emit(idx, k, False, f'{type(e).__name__}: {e}')
        return False

    for b in range(0, total, BATCH_SIZE):
        chunk = rows[b:b + BATCH_SIZE]
        items, keys, idxs = [], [], []
        for j, row in enumerate(chunk):
            idx = b + j + 1
            try:
                items.append(_build_item(a, row))
                keys.append(str(row.get('银行账号') or ''))
                idxs.append(idx)
            except Exception as e:
                emit(idx, str(row.get('银行账号') or ''), False, str(e))
        if not items:
            continue
        if log:
            log(f'批次 {b // BATCH_SIZE + 1}: 提交 {len(items)} 条...')
        body = _common_body(common)
        body['applyItemVoList'] = items
        batch_ok, msg = False, ''
        try:
            resp = a._post('/api/v1/confirm/office/batchApply', body)
            head = resp.get('head', {})
            if head.get('returnCode') == '00000':
                serials = (resp.get('bizContent') or {}).get('upstreamEventSerialNo') or []
                for i, k in enumerate(keys):
                    sn = serials[i] if i < len(serials) else ''
                    emit(idxs[i], k, True, f'编号 {sn}', sn)
                    if log:
                        log(f'  {k} → {sn}')
                batch_ok = True
            else:
                msg = head.get('returnMessage', '未知错误')
        except Exception as e:
            msg = f'{type(e).__name__}: {e}'
        if not batch_ok:
            # 整批未通过（多半是其中某条填不完整/不合格）→ 逐条提交，剔除过不去的条目
            if log:
                log(f'整批未通过（{msg}），改为逐条提交…')
            for it, k, idx in zip(items, keys, idxs):
                submit_single(it, k, idx)

    if results and not any(r['状态'] == '成功' for r in results):
        sample = next((r.get('失败原因') for r in results if r.get('失败原因')), '未知')
        raise ApiError(f'全部未写入成功（整批与逐条均失败，样例原因：{sample}）')
    return results


# --------------------------------------------------------------------------
# 批量下载（API 直连，替代 DOM 模拟点击）
# --------------------------------------------------------------------------
# 状态名 → 状态码（从列表接口 confirmationSysStatus/confirmationSysStatusName 实测得到）。
# 「待验收」才是「操作」列带下载入口、可批量下载回函附件的状态；「验收超期」等不可下载。
STATUS_NAME_TO_CODE = {
    "待提交(事务所)": "010", "待审核(事务所)": "020", "待授权": "101",
    "待处理": "105", "待提交(银行)": "110", "待审核(银行)": "120",
    "待验收": "012", "验收通过": "013", "验收不通过": "014",
    "待参数校验": "100", "验收超期": "0122", "平台校验不通过": "1001",
    "转发失败": "0002", "参数校验不通过": "1001", "已撤销": "1010",
    "已退回": "1010", "授权超期": "1012", "授权不通过": "1002", "制函失败": "1051",
}
# 可下载回函附件的状态码（「待验收」）。其余状态调用 batchDownLoad 会被平台拒绝。
DOWNLOADABLE_STATUS_CODES = ["012"]


def status_codes_for(status_names) -> list[str]:
    """把状态名列表（config.DOWNLOAD_STATUSES）转成状态码列表；未知名保留原名（可能已是码）。"""
    return [STATUS_NAME_TO_CODE.get(n, n) for n in (status_names or [])]


def download_confirmations_zip(serials, session_file=None, log=None) -> bytes:
    """POST /api/v1/confirm/office/batchDownLoad 批量下载回函附件 ZIP。

    serials: 函证编号（upstreamEventSerialNo）列表。
    返回 ZIP 文件二进制（bytes）；平台拒绝时抛出 RuntimeError（带真实原因）。
    """
    if not serials:
        raise ValueError("没有可下载的函证编号")
    token = ensure_token(session_file, log)
    body = json.dumps({"upstreamEventSerialNoList": list(serials)},
                      ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(config.SITE + "api/v1/confirm/office/batchDownLoad",
                                 data=body, method="POST")
    req.add_header("Authorization", token)
    req.add_header("Content-Type", "application/json;charset=UTF-8")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            data = r.read()
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        raise RuntimeError(f"批量下载接口返回 {e.code}：{detail or e.reason}") from e
    # 平台在拒绝时可能仍返回 200 + JSON 错误体（而非 ZIP），做一次轻量判型
    if data[:2] == b"PK" or data[:4] == b"\x50\x4b\x03\x04":
        return data
    # 非 ZIP：尝试解析为 JSON 错误信息
    try:
        obj = json.loads(data.decode("utf-8", "replace"))
        head = (obj or {}).get("head") or {}
        msg = str(head.get("returnMessage") or "") or str(obj)
        raise RuntimeError(f"平台拒绝下载：{msg}")
    except RuntimeError:
        raise
    except Exception:
        raise RuntimeError(f"下载返回非 ZIP 内容（{len(data)} 字节）")


def default_common(a, project_id) -> dict:
    """取平台默认回函/经办人信息（按项目），用于逐条制函的公共区。"""
    if not project_id:
        return {}
    q = urllib.parse.urlencode({'projectId': project_id})
    d = a._get('/api/v1/confirm/office/getDefaultFeedbackContacts?' + q).get('bizContent') or {}
    return {
        '回函地址': d.get('address') or '',
        '回函联系人': d.get('contact') or '',
        '回函电话': d.get('phone') or '',
        '回函传真': d.get('fax') or '',
        '回函电子邮箱': d.get('mail') or '',
        '回函邮编': d.get('postalCode') or '',
        '会计师事务所经办人姓名': d.get('userName') or '',
        '会计师事务所经办人职务': d.get('duties') or '',
        '会计师事务所经办人电话': d.get('phone') or '',
    }


def dispatch_make(rows, common=None, session_file=None, progress=None, log=None) -> list:
    """逐条制函（API 直连）：每行提交 1 条。日期用「询证开始/结束日期」。
    公共区（回函/经办人）优先用传入 common，否则按项目取平台默认；失败跳过并记录。"""
    token = ensure_token(session_file, log)
    a = _Api(token, log)
    results = []
    total = len(rows)
    cache = {}
    if log:
        log(f'逐条制函 API 直连，共 {total} 条')
    for i, row in enumerate(rows, 1):
        k = str(row.get('银行账号') or '')
        try:
            begin = str(row.get('询证开始日期') or '')[:10]
            end = str(row.get('询证结束日期') or '')[:10]
            pid = a.project(str(row.get('项目名称') or '').strip())
            cm = common or cache.get(pid)
            if cm is None:
                try:
                    cm = default_common(a, pid)
                except Exception:
                    cm = {}
                cache[pid] = cm
            item = _build_item(a, row, begin=begin, end=end)
            tt = {'格式一': '1', '格式二': '2', '验资业务': '3'}.get(
                str(row.get('函证模板') or '').strip())
            if tt:
                item['templateType'] = tt
            body = _common_body(cm)
            body['applyItemVoList'] = [item]
            resp = a._post('/api/v1/confirm/office/batchApply', body)
            head = resp.get('head', {})
            if head.get('returnCode') == '00000':
                sn = ((resp.get('bizContent') or {}).get('upstreamEventSerialNo') or [''])[0]
                r = {'银行账号': k, '状态': '成功', '失败原因': f'编号 {sn}', '函证编号': sn}
            else:
                r = {'银行账号': k, '状态': '失败', '失败原因': head.get('returnMessage', '未知')}
        except Exception as e:
            r = {'银行账号': k, '状态': '失败', '失败原因': f'{type(e).__name__}: {e}'}
        results.append(r)
        if progress:
            progress(i, total, r)
        if log and r['状态'] == '成功':
            log(f'  {k} → {r["失败原因"]}')
    if results and not any(r['状态'] == '成功' for r in results):
        sample = next((r.get('失败原因') for r in results if r.get('失败原因')), '未知')
        raise ApiError(f'逐条制函全部未写入成功（{len(results)} 条均失败，样例原因：{sample}）')
    return results
