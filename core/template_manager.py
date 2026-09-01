# -*- coding: utf-8 -*-
"""模板管理：集中管理用户模板 + 开户行全称识别
职责: 模板注册表(data/templates/index.json) + 模板文件复制/删除/查询 +
     开户行全称拆分(银行名称/开户行名称) + 识别结果写入模板。
模板类型: dispatch(发函清单/逐条制函) / batch_make(批量制函) / batch_download(公司清单)。
"""
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

from core import config

TYPES = ("dispatch", "batch_make", "batch_download")

# 常见银行全称（按长度降序匹配，优先长名；正则兜底处理未列出的银行）
BANK_NAMES = [
    "中国邮政储蓄银行股份有限公司",
    "中国工商银行股份有限公司",
    "中国农业银行股份有限公司",
    "中国建设银行股份有限公司",
    "上海浦东发展银行股份有限公司",
    "交通银行股份有限公司",
    "招商银行股份有限公司",
    "中信银行股份有限公司",
    "中国民生银行股份有限公司",
    "中国光大银行股份有限公司",
    "兴业银行股份有限公司",
    "华夏银行股份有限公司",
    "平安银行股份有限公司",
    "广发银行股份有限公司",
    "浙商银行股份有限公司",
    "渤海银行股份有限公司",
    "恒丰银行股份有限公司",
    "中国银行股份有限公司",
    "中国农业发展银行",
    "国家开发银行",
    "中国进出口银行",
    "北京银行股份有限公司",
    "上海银行股份有限公司",
    "江苏银行股份有限公司",
    "南京银行股份有限公司",
    "宁波银行股份有限公司",
    "杭州银行股份有限公司",
    "贵阳银行股份有限公司",
    "贵州银行股份有限公司",
    "成都银行股份有限公司",
    "重庆银行股份有限公司",
    "长沙银行股份有限公司",
    "徽商银行股份有限公司",
    "天津银行股份有限公司",
    "广州银行股份有限公司",
    "郑州银行股份有限公司",
    "青岛银行股份有限公司",
    "汉口银行股份有限公司",
    "西安银行股份有限公司",
    "哈尔滨银行股份有限公司",
    "吉林银行股份有限公司",
    "大连银行股份有限公司",
    "厦门银行股份有限公司",
    "江西银行股份有限公司",
    "中原银行股份有限公司",
    "湖北银行股份有限公司",
    "湖南银行股份有限公司",
    "四川银行股份有限公司",
    "广西北部湾银行股份有限公司",
    "海南银行股份有限公司",
    "富滇银行股份有限公司",
    "甘肃银行股份有限公司",
    "长安银行股份有限公司",
    "河北银行股份有限公司",
    "山西银行股份有限公司",
    "龙江银行股份有限公司",
    "东莞银行股份有限公司",
    "广东华兴银行股份有限公司",
    "珠海华润银行股份有限公司",
    "广东南粤银行股份有限公司",
    "厦门国际银行股份有限公司",
    "福建海峡银行股份有限公司",
    "泉州银行股份有限公司",
    "九江银行股份有限公司",
    "赣州银行股份有限公司",
    "上饶银行股份有限公司",
    "烟台银行股份有限公司",
    "潍坊银行股份有限公司",
    "威海市商业银行股份有限公司",
    "日照银行股份有限公司",
    "德州银行股份有限公司",
    "东营银行股份有限公司",
    "济宁银行股份有限公司",
    "泰安银行股份有限公司",
    "莱商银行股份有限公司",
    "临商银行股份有限公司",
    "枣庄银行股份有限公司",
    "浙江泰隆商业银行股份有限公司",
    "浙江民泰商业银行股份有限公司",
    "浙江稠州商业银行股份有限公司",
    "温州银行股份有限公司",
    "台州银行股份有限公司",
    "绍兴银行股份有限公司",
    "嘉兴银行股份有限公司",
    "湖州银行股份有限公司",
    "金华银行股份有限公司",
    "中信百信银行股份有限公司",
    "深圳前海微众银行股份有限公司",
    "浙江网商银行股份有限公司",
    "江苏苏宁银行股份有限公司",
    "四川新网银行股份有限公司",
    "武汉众邦银行股份有限公司",
    "湖南三湘银行股份有限公司",
    "重庆富民银行股份有限公司",
    "福建华通银行股份有限公司",
    "吉林亿联银行股份有限公司",
    "威海蓝海银行股份有限公司",
    "辽宁振兴银行股份有限公司",
    "安徽新安银行股份有限公司",
    "北京中关村银行股份有限公司",
    "上海华瑞银行股份有限公司",
    "天津金城银行股份有限公司",
    "温州民商银行股份有限公司",
    "梅州客商银行股份有限公司",
    "江西裕民银行股份有限公司",
    "无锡锡商银行股份有限公司",
]

# 开户行后缀（用于识别"开户行名称"的完整性校验/提示）
BRANCH_SUFFIXES = ("支行", "分行", "营业部", "分理处", "办事处", "储蓄所")


def _index_file() -> Path:
    return config.MANAGED_TEMPLATES_DIR / "index.json"


def _load_index() -> dict:
    if _index_file().exists():
        try:
            return json.loads(_index_file().read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_index(index: dict) -> bool:
    """写注册表；失败返回 False（不抛异常，由调用方决定提示）"""
    try:
        config.MANAGED_TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
        _index_file().write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except Exception:
        return False


def list_templates(ttype: str | None = None) -> list[dict]:
    """列出模板（仅模板管理中手动添加注册的）。ttype 为 None 返回全部，否则只返回该类型。
    返回 [{name, type, file, created_at}]，按创建时间排序。"""
    index = _load_index()
    out = []
    for name, meta in index.items():
        if ttype and meta.get("type") != ttype:
            continue
        out.append({"name": name, **meta})
    out.sort(key=lambda x: x.get("created_at", ""))
    return out


def detect_template_type(path) -> str:
    """根据模板表头自动识别类型: dispatch(发函清单)/batch_make(批量制函)/batch_download(公司清单)。
    识别顺序: 询证基准日→批量制函; 询证开始/结束日期→发函清单; 公司名称→公司清单; 默认发函清单。
    文件无法读取/非有效 Excel 时返回默认 dispatch（不抛异常）。"""
    from openpyxl import load_workbook
    wb = None
    try:
        wb = load_workbook(path, read_only=True)
        ws = wb["发函清单"] if "发函清单" in wb.sheetnames else wb.worksheets[0]
        headers = [str(c.value).strip() if c.value is not None else "" for c in ws[1]]
    except Exception:
        return "dispatch"
    finally:
        if wb is not None:
            try:
                wb.close()
            except Exception:
                pass
    if "询证基准日" in headers:
        return "batch_make"
    if "询证开始日期" in headers or "询证结束日期" in headers:
        return "dispatch"
    if "公司名称" in headers:
        return "batch_download"
    return "dispatch"


def add_template(name: str, ttype: str, src_path) -> str:
    """注册模板到模板目录。返回模板名。
    源文件已在模板目录时直接注册（不复制）；否则复制到目录。
    模板名已存在时抛 FileExistsError（不自动重命名，用户自行编号）；文件不存在时抛异常。"""
    name = str(name or "").strip()
    if not name:
        raise ValueError("模板名不能为空")
    if ttype not in TYPES:
        raise ValueError(f"未知模板类型: {ttype!r}，可选: {list(TYPES)}")
    src = Path(src_path)
    if not src.exists():
        raise FileNotFoundError(f"模板文件不存在: {src}")
    config.MANAGED_TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
    dst = config.MANAGED_TEMPLATES_DIR / f"{name}.xlsx"
    if dst.exists():
        if src.resolve() == dst.resolve():
            pass  # 源文件就是目标文件（已在目录），直接注册
        else:
            raise FileExistsError(f"模板名已存在: {name}，请改名后重试（可自行编号）")
    else:
        try:
            shutil.copy2(src, dst)
        except PermissionError:
            raise OSError(f"复制模板失败：源文件可能被占用，或模板目录只读")
        except OSError as e:
            raise OSError(f"复制模板失败：{e}")
    index = _load_index()
    index[name] = {"type": ttype, "file": dst.name,
                   "created_at": datetime.now().isoformat()}
    if not _save_index(index):
        # 注册表写入失败：尝试清理刚复制的文件，避免残留
        try:
            if dst.exists():
                dst.unlink()
        except Exception:
            pass
        raise OSError(f"模板注册表写入失败（{_index_file()}），请检查模板目录权限")
    return name


def remove_template(name: str) -> bool:
    """删除模板文件 + 注册表项。支持未注册（手动放入目录）的模板。不存在返回 False。"""
    index = _load_index()
    removed = False
    if name in index:
        f = config.MANAGED_TEMPLATES_DIR / index[name]["file"]
        if f.exists():
            try:
                f.unlink()
            except Exception:
                pass
        del index[name]
        _save_index(index)
        removed = True
    else:
        f = config.MANAGED_TEMPLATES_DIR / f"{name}.xlsx"
        if f.exists():
            try:
                f.unlink()
            except Exception:
                pass
            removed = True
    return removed


def get_path(name: str) -> Path | None:
    """取模板文件绝对路径；不存在返回 None。支持未注册（手动放入目录）的模板。"""
    index = _load_index()
    meta = index.get(name)
    if meta:
        p = config.MANAGED_TEMPLATES_DIR / meta["file"]
        if p.exists():
            return p
    p = config.MANAGED_TEMPLATES_DIR / f"{name}.xlsx"
    return p if p.exists() else None


def parse_bank_fullname(fullname) -> dict:
    """开户行全称识别 → {银行名称, 开户行名称}
    例: "中国工商银行股份有限公司贵阳云岩支行"
      → 银行名称="中国工商银行股份有限公司", 开户行名称="贵阳云岩支行"
    识别顺序: ①内置银行列表(按长度降序) ②正则兜底 ③无法识别时全称放银行名称。"""
    s = str(fullname or "").strip()
    if not s:
        return {"银行名称": "", "开户行名称": ""}
    # ① 内置列表匹配（按长度降序，优先长名）
    for bank in sorted(BANK_NAMES, key=len, reverse=True):
        if s.startswith(bank):
            return {"银行名称": bank, "开户行名称": s[len(bank):].strip()}
    # ② 正则兜底: 匹配"银行"主体 + 可选"股份有限公司/有限责任公司"
    m = re.match(r"^(.*?银行(?:股份有限公司|有限责任公司)?)(.*)$", s)
    if m:
        bank = m.group(1).strip()
        rest = m.group(2).strip()
        if bank:
            return {"银行名称": bank, "开户行名称": rest}
    # ③ 无法识别
    return {"银行名称": s, "开户行名称": ""}


def parse_bank_lines(text: str) -> list[dict]:
    """按行解析开户行全称文本（每行一个），返回 [{银行名称, 开户行名称, 原始}]"""
    out = []
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        r = parse_bank_fullname(line)
        r["原始"] = line
        out.append(r)
    return out


def write_bank_names(template_path, rows: list[dict]) -> tuple[int, int]:
    """把识别结果写入模板的「银行名称」「开户行名称」列。
    追加模式：从已有数据最后一行之后开始写入，不覆盖已有参数行。
    rows: [{银行名称, 开户行名称}]。返回 (写入行数, 起始行号)。
    模板需含「银行名称」「开户行名称」表头（发函清单/批量制函模板）。"""
    from openpyxl import load_workbook
    p = Path(template_path)
    if not p.exists():
        raise FileNotFoundError(f"模板文件不存在: {p}")
    wb = load_workbook(p)
    ws = wb["发函清单"] if "发函清单" in wb.sheetnames else wb.worksheets[0]
    headers = [str(c.value).strip() if c.value is not None else "" for c in ws[1]]
    if "银行名称" not in headers or "开户行名称" not in headers:
        wb.close()
        raise ValueError("模板缺少「银行名称/开户行名称」列，请使用发函清单/批量制函模板")
    bi = headers.index("银行名称") + 1
    oi = headers.index("开户行名称") + 1
    # 找到第一个空行（整行无内容），从那里追加，不覆盖已有数据
    start = 2
    while True:
        row_vals = [ws.cell(row=start, column=c).value
                    for c in range(1, ws.max_column + 1)]
        if all(v is None or str(v).strip() == "" for v in row_vals):
            break
        start += 1
    for i, r in enumerate(rows, start=start):
        ws.cell(row=i, column=bi, value=r.get("银行名称", ""))
        ws.cell(row=i, column=oi, value=r.get("开户行名称", ""))
    try:
        wb.save(p)
    except PermissionError:
        wb.close()
        raise OSError(f"写入失败：模板文件可能正被 Excel 打开，请关闭后重试")
    except OSError as e:
        wb.close()
        raise OSError(f"写入失败：{e}")
    wb.close()
    return len(rows), start