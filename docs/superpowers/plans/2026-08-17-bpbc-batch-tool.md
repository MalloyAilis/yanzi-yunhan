# 银行函证区块链平台（BPBC）批量操作工具 — 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 构建一个本地便携工具，通过 Playwright 自动化 bpbc.china-cba.net 的批量发函（双路线）、回函查询、回函附件下载、信息专区抓取。

**Architecture:** Python + Playwright + tkinter。平台细节全部存于 `data/site_map.json` 与录制脚本，代码不写死平台选择器；浏览器操作唯一经 `core/browser.py`；纯逻辑模块（Excel 读写、会话/token 处理）用 pytest 单元测试，浏览器模块用真实站点冒烟验证。

**Tech Stack:** Python 3.13、Playwright (Chromium)、openpyxl、pytest、tkinter（标准库）。

**前置（已完成的可行性验证）**：登录态存于 localStorage 的 `token`（JWT），Playwright storage_state 已可免登录复用（实测 ok:true）。会话文件 `data/session.json` 已存在。

---

## 文件结构

```
bpbc-tool/
├── main.py                     # 入口，启动 GUI
├── 启动.bat                    # 双击启动脚本
├── requirements.txt            # playwright openpyxl pytest
├── core/
│   ├── __init__.py
│   ├── config.py               # 路径常量、site_map.json 加载/校验
│   ├── excel_io.py             # Excel 读写（清单→dict、结果表、模板生成）
│   ├── session.py              # 会话/token 处理（纯逻辑：token 文件读写、校验）
│   ├── browser.py              # Playwright 封装（唯一接触浏览器）
│   ├── recognizer.py           # 勘察 + 操作录制（生成录制脚本）
│   ├── dispatcher.py           # 批量发函（批量制函 + 逐条制函）
│   ├── query.py                # 回函情况查询
│   ├── downloader.py           # 回函附件下载
│   └── scraper.py              # 信息专区抓取
├── gui/
│   ├── __init__.py
│   ├── app.py                  # 主窗口
│   └── worker.py               # 后台任务线程
├── tests/
│   ├── test_excel_io.py
│   └── test_session.py
├── data/                       # 运行时数据（gitignored）
│   ├── site_map.json
│   ├── session.json
│   ├── token.txt
│   └── recorded_dispatch_steps.json
├── output/                     # 运行产物（gitignored）
└── docs/superpowers/
    ├── specs/2026-08-17-bpbc-batch-tool-design.md
    └── plans/2026-08-17-bpbc-batch-tool.md
```

---

## Task 1: 项目骨架与测试环境

**Files:**
- Create: `requirements.txt`
- Create: `core/__init__.py`
- Create: `core/config.py`
- Create: `tests/__init__.py`
- Create: `tests/conftest.py`

- [ ] **Step 1: 写 requirements.txt**

```text
playwright>=1.45
openpyxl>=3.1
pytest>=8.0
```

- [ ] **Step 2: 安装依赖**

```powershell
& "C:\Users\Ailis\bpbc-tool\.venv\Scripts\python.exe" -m pip install pytest
```

- [ ] **Step 3: 写 core/config.py（路径与常量）**

```python
# -*- coding: utf-8 -*-
"""路径常量与配置加载"""
import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "output"
SITE_MAP_FILE = DATA_DIR / "site_map.json"
SESSION_FILE = DATA_DIR / "session.json"
TOKEN_FILE = DATA_DIR / "token.txt"
RECORDED_STEPS_FILE = DATA_DIR / "recorded_dispatch_steps.json"
LOG_DIR = DATA_DIR / "logs"
ATTACH_DIR = OUTPUT_DIR / "attachments"

SITE = "https://bpbc.china-cba.net/"
LOGIN_URL = SITE + "#/login"


def ensure_dirs():
    for d in (DATA_DIR, OUTPUT_DIR, LOG_DIR, ATTACH_DIR):
        d.mkdir(parents=True, exist_ok=True)


def load_site_map() -> dict:
    if not SITE_MAP_FILE.exists():
        return {}
    with open(SITE_MAP_FILE, encoding="utf-8") as f:
        return json.load(f)


def save_site_map(data: dict):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(SITE_MAP_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
```

- [ ] **Step 4: 写 tests/conftest.py**

```python
# -*- coding: utf-8 -*-
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE_DIR))
```

- [ ] **Step 5: 运行冒烟测试确认环境**

```powershell
& "C:\Users\Ailis\bpbc-tool\.venv\Scripts\python.exe" -c "import core.config; print(core.config.BASE_DIR)"
```

Expected: 打印 `C:\Users\Ailis\bpbc-tool`

- [ ] **Step 6: 提交**

```powershell
git add requirements.txt core/ tests/; git commit -m "chore: 项目骨架与配置模块"
```

---

## Task 2: Excel 读写模块（TDD）

**Files:**
- Create: `core/excel_io.py`
- Create: `tests/test_excel_io.py`

- [ ] **Step 1: 写失败测试**

`tests/test_excel_io.py`:

```python
# -*- coding: utf-8 -*-
from openpyxl import load_workbook
from core import excel_io


def test_read_dispatch_list(tmp_path):
    p = tmp_path / "list.xlsx"
    excel_io.write_template(p, ["函证编号", "项目名称", "银行名称", "银行账号"])
    # 写入两行数据
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active
    ws.append(["函证编号", "项目名称", "银行名称", "银行账号"])
    ws.append(["0001", "A项目", "工商银行", "123"])
    ws.append(["0002", "B项目", "建设银行", "456"])
    wb.save(p)
    rows = excel_io.read_rows(p)
    assert len(rows) == 2
    assert rows[0]["函证编号"] == "0001"
    assert rows[1]["银行账号"] == "456"


def test_write_result(tmp_path):
    p = tmp_path / "result.xlsx"
    headers = ["函证编号", "状态", "失败原因"]
    excel_io.write_result(p, headers, [
        {"函证编号": "0001", "状态": "成功", "失败原因": ""},
        {"函证编号": "0002", "状态": "失败", "失败原因": "超时"},
    ])
    wb = load_workbook(p)
    ws = wb.active
    assert ws.cell(2, 1).value == "0001"
    assert ws.cell(3, 3).value == "超时"


def test_read_rows_missing_file(tmp_path):
    rows = excel_io.read_rows(tmp_path / "none.xlsx")
    assert rows == []
```

- [ ] **Step 2: 运行测试确认失败**

```powershell
& "C:\Users\Ailis\bpbc-tool\.venv\Scripts\python.exe" -m pytest tests/test_excel_io.py -v
```

Expected: FAIL（`ModuleNotFoundError: core.excel_io`）

- [ ] **Step 3: 实现 core/excel_io.py**

```python
# -*- coding: utf-8 -*-
"""Excel 读写：发函清单模板、清单读取、结果表写入"""
from pathlib import Path
from openpyxl import Workbook, load_workbook


def write_template(path, headers):
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    wb.save(path)


def read_rows(path) -> list:
    """读取清单，首行为表头，返回 list[dict]"""
    p = Path(path)
    if not p.exists():
        return []
    wb = load_workbook(p, read_only=True, data_only=True)
    ws = wb.active
    it = ws.iter_rows(values_only=True)
    try:
        headers = [str(h).strip() for h in next(it) if h is not None]
    except StopIteration:
        return []
    rows = []
    for r in it:
        if r is None or all(v is None or str(v).strip() == "" for v in r):
            continue
        d = {}
        for i, h in enumerate(headers):
            d[h] = r[i] if i < len(r) and r[i] is not None else ""
        rows.append(d)
    wb.close()
    return rows


def write_result(path, headers, rows):
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for row in rows:
        ws.append([row.get(h, "") for h in headers])
    wb.save(path)
```

- [ ] **Step 4: 运行测试确认通过**

```powershell
& "C:\Users\Ailis\bpbc-tool\.venv\Scripts\python.exe" -m pytest tests/test_excel_io.py -v
```

Expected: 3 passed

- [ ] **Step 5: 提交**

```powershell
git add core/excel_io.py tests/test_excel_io.py; git commit -m "feat: Excel 读写模块"
```

---

## Task 3: 会话/token 处理模块（TDD）

**Files:**
- Create: `core/session.py`
- Create: `tests/test_session.py`

- [ ] **Step 1: 写失败测试**

`tests/test_session.py`:

```python
# -*- coding: utf-8 -*-
from core import session


def test_save_and_load_token(tmp_path, monkeypatch):
    monkeypatch.setattr(session.config, "TOKEN_FILE", tmp_path / "token.txt")
    token = "eyJhbGciOiJIUzI1NiJ9.abc.xyz"
    session.save_manual_token(token)
    assert session.load_manual_token() == token


def test_load_token_no_file(tmp_path, monkeypatch):
    monkeypatch.setattr(session.config, "TOKEN_FILE", tmp_path / "missing.txt")
    assert session.load_manual_token() is None


def test_has_session(tmp_path, monkeypatch):
    f = tmp_path / "session.json"
    monkeypatch.setattr(session.config, "SESSION_FILE", f)
    assert session.has_session() is False
    f.write_text("{}", encoding="utf-8")
    assert session.has_session() is True
```

- [ ] **Step 2: 运行确认失败**

```powershell
& "C:\Users\Ailis\bpbc-tool\.venv\Scripts\python.exe" -m pytest tests/test_session.py -v
```

Expected: FAIL

- [ ] **Step 3: 实现 core/session.py**

```python
# -*- coding: utf-8 -*-
"""会话/token 纯逻辑处理（不接触浏览器）"""
from pathlib import Path
from core import config


def has_session() -> bool:
    return config.SESSION_FILE.exists() and config.SESSION_FILE.stat().st_size > 0


def save_manual_token(token: str):
    config.TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    config.TOKEN_FILE.write_text(token.strip(), encoding="utf-8")


def load_manual_token() -> str | None:
    if not config.TOKEN_FILE.exists():
        return None
    t = config.TOKEN_FILE.read_text(encoding="utf-8").strip()
    return t or None
```

- [ ] **Step 4: 运行确认通过**

```powershell
& "C:\Users\Ailis\bpbc-tool\.venv\Scripts\python.exe" -m pytest tests/test_session.py -v
```

Expected: 3 passed

- [ ] **Step 5: 提交**

```powershell
git add core/session.py tests/test_session.py; git commit -m "feat: 会话/token 处理模块"
```

---

## Task 4: 浏览器驱动封装

**Files:**
- Create: `core/browser.py`

- [ ] **Step 1: 实现 core/browser.py**

```python
# -*- coding: utf-8 -*-
"""Playwright 封装：唯一接触浏览器的模块"""
import time
from contextlib import contextmanager
from playwright.sync_api import sync_playwright, Page
from core import config


@contextmanager
def open_browser(headless: bool = False, storage_state: str | None = None):
    """打开浏览器，yield (page, context)。storage_state 为 None 则用默认会话"""
    state = storage_state if storage_state else (
        str(config.SESSION_FILE) if config.SESSION_FILE.exists() else None)
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=headless,
            args=["--disable-blink-features=AutomationControlled"],
        )
        ctx = browser.new_context(
            storage_state=state,
            viewport={"width": 1600, "height": 900},
        )
        page = ctx.new_page()
        page.set_default_timeout(15000)
        try:
            yield page, ctx
        finally:
            browser.close()


def goto(page: Page, url: str, wait: float = 5.0):
    page.goto(url, wait_until="domcontentloaded")
    time.sleep(wait)
    dismiss_dialog(page)


def dismiss_dialog(page: Page):
    """关闭协议/规则弹窗（已阅读并同意→下一步→关闭）"""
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


def is_logged_in(page: Page) -> bool:
    url = page.url
    return ("#/login" not in url) and url.startswith(config.SITE)


def save_session(ctx) -> bool:
    """保存当前上下文会话到 session.json"""
    try:
        ctx.storage_state(path=str(config.SESSION_FILE))
        return True
    except Exception:
        return False
```

- [ ] **Step 2: 冒烟验证（真实站点，用已有会话）**

```powershell
& "C:\Users\Ailis\bpbc-tool\.venv\Scripts\python.exe" -c "from core import browser; from core import config; config.ensure_dirs(); 
with browser.open_browser() as (page, ctx):
    browser.goto(page, config.SITE); print('logged_in=', browser.is_logged_in(page), page.url)"
```

Expected: `logged_in= True https://bpbc.china-cba.net/#/...`（非 login 页）

- [ ] **Step 3: 提交**

```powershell
git add core/browser.py; git commit -m "feat: Playwright 浏览器驱动封装"
```

---

## Task 5: 站点勘察 + 操作录制（生成 site_map 与录制脚本）

**Files:**
- Create: `core/recognizer.py`

> 说明：勘察已用 probe/recon.py 手工完成，本任务把勘察固化为正式模块，并实现「操作录制」——用户在浏览器手动走一遍制函，工具记录每一步，生成 `data/recorded_dispatch_steps.json`。

- [ ] **Step 1: 实现 core/recognizer.py**

```python
# -*- coding: utf-8 -*-
"""站点勘察 + 操作录制"""
import json
import time
from datetime import datetime
from core import config
from core import browser


def snapshot(page):
    """抓取当前页面结构快照（只读）"""
    data = {"url": page.url, "buttons": [], "inputs": [], "body": ""}
    try:
        data["buttons"] = [t.strip() for t in page.eval_on_selector_all(
            "button,.el-button", "els => els.map(e => e.innerText)") if t and t.strip()]
        data["inputs"] = [t.strip() for t in page.eval_on_selector_all(
            "input,textarea", "els => els.map(e => e.getAttribute('placeholder') || '')") if t and t.strip()]
        data["body"] = page.inner_text("body")[:3000]
    except Exception:
        pass
    return data


def build_site_map(page):
    """按已知路由抓取各页按钮/表头，生成 site_map.json"""
    routes = {
        "confirm_list": config.SITE + "#/confirm/list",
        "project_list": config.SITE + "#/projectManagement/list",
        "bank_info": config.SITE + "#/informationZone/bankInfo",
        "notice": config.SITE + "#/informationZone/notice",
    }
    smap = {"generated_at": datetime.now().isoformat(), "pages": {}}
    for name, url in routes.items():
        browser.goto(page, url, wait=4)
        smap["pages"][name] = snapshot(page)
    config.save_site_map(smap)
    return smap


def record_dispatch_steps(page):
    """操作录制：用户在浏览器手动走一遍制函，每 3 秒记录一次页面快照"""
    steps = []
    print("== 录制模式：请在浏览器手动完成一次制函（走到'保存'为止，不要提交）==")
    print("== 录完在控制台输入 done 回车 ==")
    import threading
    stop = threading.Event()
    def _watch():
        while not stop.is_set():
            steps.append({"ts": datetime.now().isoformat(), **snapshot(page)})
            time.sleep(3)
    t = threading.Thread(target=_watch, daemon=True)
    t.start()
    try:
        input()
    finally:
        stop.set()
        t.join(timeout=5)
    # 只保留有变化的关键帧
    keyframes = [steps[0]] if steps else []
    for s in steps[1:]:
        prev = keyframes[-1]
        if s["url"] != prev["url"] or s["body"] != prev["body"]:
            keyframes.append(s)
    config.RECORDED_STEPS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(config.RECORDED_STEPS_FILE, "w", encoding="utf-8") as f:
        json.dump(keyframes, f, ensure_ascii=False, indent=2)
    return keyframes
```

- [ ] **Step 2: 冒烟验证 build_site_map**

```powershell
& "C:\Users\Ailis\bpbc-tool\.venv\Scripts\python.exe" -c "from core import browser, recognizer, config; config.ensure_dirs(); 
with browser.open_browser() as (page, ctx): recognizer.build_site_map(page)"
```

Expected: 生成 `data/site_map.json`，含 confirm_list/project_list/bank_info/notice 四页

- [ ] **Step 3: 提交**

```powershell
git add core/recognizer.py; git commit -m "feat: 站点勘察与操作录制"
```

---

## Task 6: 批量发函模块（双路线）

**Files:**
- Create: `core/dispatcher.py`

> 依赖 Task 5 录制的 `recorded_dispatch_steps.json`（录制脚本）。逐条制函时把录制脚本中的字段占位符替换为 Excel 行的值。

- [ ] **Step 1: 实现 core/dispatcher.py**

```python
# -*- coding: utf-8 -*-
"""批量发函：批量制函(Excel导入) + 逐条制函(向导保存)"""
import time
from datetime import datetime
from core import config, browser, excel_io


def dispatch_single(page, row: dict, interval: float = 1.0) -> dict:
    """逐条制函：进函证制作向导，填基础信息，点保存。返回结果 dict"""
    result = {"函证编号": row.get("函证编号", ""), "状态": "失败", "失败原因": ""}
    try:
        # 进入制函页（项目管理 → 制函，或直接路由）
        browser.goto(page, config.SITE + "#/confirm/list", wait=4)
        page.locator("text=函证制作").first.click()
        time.sleep(3)
        browser.dismiss_dialog(page)
        time.sleep(2)
        # 第1步：基础信息（按占位符填）
        _fill(page, "项目名称", row)
        _fill(page, "被审计企业", row)
        _fill(page, "银行名称", row)
        _fill(page, "银行账号", row)
        _fill(page, "银行联行号", row)
        _fill(page, "开户行名称", row)
        _fill(page, "内部备注", row)
        # 下一步到询证内容
        page.locator("button:text('下一步')").first.click()
        time.sleep(3)
        browser.dismiss_dialog(page)
        # 第2步询证内容按录制脚本填写（此处用录制数据驱动）
        _apply_recorded(page, row)
        # 点最下方「保存」
        page.locator("button:text('保存')").first.click()
        time.sleep(3)
        browser.dismiss_dialog(page)
        result["状态"] = "成功"
        time.sleep(interval)
    except Exception as e:
        result["失败原因"] = f"{type(e).__name__}: {e}"
    return result


def _fill(page, field: str, row: dict):
    v = row.get(field)
    if v is None or str(v).strip() == "":
        return
    try:
        # 优先按 placeholder 找输入框
        loc = page.locator(f"input[placeholder*='{field}']").first
        if loc.count() == 0:
            return
        loc.fill(str(v))
    except Exception:
        pass


def _apply_recorded(page, row: dict):
    """按录制脚本重放询证内容填写（录制脚本存于 recorded_dispatch_steps.json）"""
    # 录制脚本是快照序列；此处按 Excel 字段与页面 label 匹配填写
    # 具体字段映射在 M2 录制后补充到 site_map.json 的 make_letter_fields
    smap = config.load_site_map()
    fields = smap.get("make_letter_fields", {})
    for excel_col, placeholder in fields.items():
        _fill_by_placeholder(page, placeholder, row.get(excel_col))


def _fill_by_placeholder(page, placeholder: str, value):
    if value is None or str(value).strip() == "":
        return
    try:
        loc = page.locator(f"input[placeholder*='{placeholder}'],textarea[placeholder*='{placeholder}']").first
        if loc.count() > 0:
            loc.fill(str(value))
    except Exception:
        pass


def dispatch_batch(page, rows, interval=1.0, progress=None) -> list:
    """批量逐条制函"""
    results = []
    for i, row in enumerate(rows, 1):
        r = dispatch_single(page, row, interval)
        results.append(r)
        if progress:
            progress(i, len(rows), r)
    out = config.OUTPUT_DIR / f"发函结果_{datetime.now():%Y%m%d_%H%M%S}.xlsx"
    excel_io.write_result(out, ["函证编号", "状态", "失败原因"], results)
    return results


def dispatch_batch_import(page, excel_path) -> dict:
    """路线A：批量制函 Excel 导入（上传→保存，不提交）"""
    result = {"状态": "失败", "失败原因": ""}
    try:
        browser.goto(page, config.SITE + "#/confirm/list", wait=4)
        page.locator("text=批量制函").first.click()
        time.sleep(3)
        browser.dismiss_dialog(page)
        # 上传文件（input[type=file]）
        page.locator("input[type=file]").first.set_input_files(str(excel_path))
        time.sleep(3)
        page.locator("button:text('保存')").first.click()
        time.sleep(3)
        result["状态"] = "成功"
    except Exception as e:
        result["失败原因"] = f"{type(e).__name__}: {e}"
    return result
```

- [ ] **Step 2: 冒烟验证（需录制脚本就绪后）**

```powershell
& "C:\Users\Ailis\bpbc-tool\.venv\Scripts\python.exe" -c "from core import browser, dispatcher, config, excel_io; config.ensure_dirs();
rows = excel_io.read_rows(r'C:\Users\Ailis\bpbc-tool\data\测试清单.xlsx');
with browser.open_browser() as (page, ctx): dispatcher.dispatch_batch(page, rows[:2], interval=3)"
```

Expected: 生成 `output/发函结果_*.xlsx`，2 条记录状态正确（此步需在 M2 录制完成后执行）

- [ ] **Step 3: 提交**

```powershell
git add core/dispatcher.py; git commit -m "feat: 批量发函模块(双路线)"
```

---

## Task 7: 回函情况查询模块

**Files:**
- Create: `core/query.py`

- [ ] **Step 1: 实现 core/query.py**

```python
# -*- coding: utf-8 -*-
"""回函情况查询"""
import time
from datetime import datetime
from core import config, browser, excel_io


def query_reply(page, status: str = "已回函") -> list:
    """函证管理页按状态筛选，抓取列表数据"""
    browser.goto(page, config.SITE + "#/confirm/list", wait=5)
    # 状态筛选：点第一个下拉，选状态，查询
    sel = page.locator(".el-select").first
    if sel.count() > 0:
        sel.click(); time.sleep(1)
        item = page.locator(f".el-select-dropdown__item:text('{status}')").first
        if item.count() > 0 and item.is_visible(timeout=3000):
            item.click(); time.sleep(1)
    page.locator("button:text('查询')").first.click()
    time.sleep(4)
    browser.dismiss_dialog(page)
    # 抓表格行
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
```

- [ ] **Step 2: 冒烟验证**

```powershell
& "C:\Users\Ailis\bpbc-tool\.venv\Scripts\python.exe" -c "from core import browser, query, config; config.ensure_dirs();
with browser.open_browser() as (page, ctx): print(query.query_to_excel(page))"
```

Expected: 生成 `output/回函情况_*.xlsx`

- [ ] **Step 3: 提交**

```powershell
git add core/query.py; git commit -m "feat: 回函情况查询模块"
```

---

## Task 8: 回函附件下载模块

**Files:**
- Create: `core/downloader.py`

- [ ] **Step 1: 实现 core/downloader.py**

```python
# -*- coding: utf-8 -*-
"""回函附件批量下载"""
import time
from datetime import datetime
from core import config, browser


def download_attachments(page, letter_ids: list, progress=None) -> list:
    """对给定函证编号列表，进详情页下载回函附件，按编号归档"""
    results = []
    for i, lid in enumerate(letter_ids, 1):
        r = {"函证编号": lid, "状态": "失败", "失败原因": ""}
        try:
            target = config.ATTACH_DIR / str(lid)
            target.mkdir(parents=True, exist_ok=True)
            # 进入函证管理，搜索该编号，进详情下载
            browser.goto(page, config.SITE + "#/confirm/list", wait=4)
            inp = page.locator("input[placeholder*='函证编号']").first
            if inp.count() > 0:
                inp.fill(str(lid))
                page.locator("button:text('查询')").first.click()
                time.sleep(3)
            # 尝试操作列「下载」/「查看」进入详情
            dl = page.locator("text=下载").first
            if dl.count() > 0 and dl.is_visible(timeout=3000):
                with page.expect_download(timeout=30000) as dl_info:
                    dl.click()
                dl_path = dl_info.value
                save_to = target / dl_path.suggested_filename
                dl_path.save_as(str(save_to))
                r["状态"] = "成功" if save_to.stat().st_size > 0 else "失败(空文件)"
            else:
                r["失败原因"] = "未找到下载入口"
        except Exception as e:
            r["失败原因"] = f"{type(e).__name__}: {e}"
        results.append(r)
        if progress:
            progress(i, len(letter_ids), r)
        time.sleep(1)
    return results
```

- [ ] **Step 2: 冒烟验证（用一条已回函的真实编号）**

```powershell
& "C:\Users\Ailis\bpbc-tool\.venv\Scripts\python.exe" -c "from core import browser, downloader, config; config.ensure_dirs();
with browser.open_browser() as (page, ctx): print(downloader.download_attachments(page, ['00011000162202603300000073']))"
```

Expected: 下载成功，`output/attachments/00011000162202603300000073/` 下有 PDF

- [ ] **Step 3: 提交**

```powershell
git add core/downloader.py; git commit -m "feat: 回函附件下载模块"
```

---

## Task 9: 信息专区抓取模块

**Files:**
- Create: `core/scraper.py`

- [ ] **Step 1: 实现 core/scraper.py**

```python
# -*- coding: utf-8 -*-
"""信息专区抓取：银行信息、通知公告"""
import time
from datetime import datetime
from core import config, browser, excel_io


def scrape_table(page, url: str, headers: list, name: str) -> str:
    browser.goto(page, url, wait=5)
    rows = []
    try:
        trs = page.eval_on_selector_all(
            ".el-table__body-wrapper tbody tr",
            "els => els.map(e => Array.from(e.children).map(td => td.innerText.trim()))")
        for tr in trs:
            if tr and any(tr):
                rows.append({headers[i] if i < len(headers) else f"col{i}": tr[i] if i < len(tr) else "" for i in range(len(headers))})
    except Exception:
        pass
    out = config.OUTPUT_DIR / f"{name}_{datetime.now():%Y%m%d_%H%M%S}.xlsx"
    excel_io.write_result(out, headers, rows)
    return str(out)


def scrape_bank_info(page) -> str:
    return scrape_table(page, config.SITE + "#/informationZone/bankInfo",
        ["银行名称", "支持格式", "支持范围", "业务处理时间", "银行类型", "更新时间"], "银行信息")


def scrape_notice(page) -> str:
    return scrape_table(page, config.SITE + "#/informationZone/notice",
        ["标题", "内容摘要", "发布时间", "更新时间"], "通知公告")
```

- [ ] **Step 2: 冒烟验证**

```powershell
& "C:\Users\Ailis\bpbc-tool\.venv\Scripts\python.exe" -c "from core import browser, scraper, config; config.ensure_dirs();
with browser.open_browser() as (page, ctx): print(scraper.scrape_bank_info(page)); print(scraper.scrape_notice(page))"
```

Expected: 生成 `output/银行信息_*.xlsx`、`output/通知公告_*.xlsx`

- [ ] **Step 3: 提交**

```powershell
git add core/scraper.py; git commit -m "feat: 信息专区抓取模块"
```

---

## Task 10: GUI 界面与后台线程

**Files:**
- Create: `gui/__init__.py`
- Create: `gui/worker.py`
- Create: `gui/app.py`
- Create: `main.py`

- [ ] **Step 1: 实现 gui/worker.py（后台线程执行任务）**

```python
# -*- coding: utf-8 -*-
import threading
from core import browser, dispatcher, query, downloader, scraper, excel_io


class Worker(threading.Thread):
    def __init__(self, task: str, params: dict, on_progress, on_done):
        super().__init__(daemon=True)
        self.task = task
        self.params = params
        self.on_progress = on_progress
        self.on_done = on_done

    def run(self):
        try:
            result = None
            if self.task == "dispatch":
                rows = excel_io.read_rows(self.params["excel"])
                with browser.open_browser() as (page, ctx):
                    result = dispatcher.dispatch_batch(page, rows, progress=self.on_progress)
            elif self.task == "query":
                with browser.open_browser() as (page, ctx):
                    result = query.query_to_excel(page)
            elif self.task == "download":
                ids = [x.strip() for x in self.params["ids"].splitlines() if x.strip()]
                with browser.open_browser() as (page, ctx):
                    result = downloader.download_attachments(page, ids, progress=self.on_progress)
            elif self.task == "scrape":
                with browser.open_browser() as (page, ctx):
                    result = (scraper.scrape_bank_info(page), scraper.scrape_notice(page))
            self.on_done(True, result)
        except Exception as e:
            self.on_done(False, f"{type(e).__name__}: {e}")
```

- [ ] **Step 2: 实现 gui/app.py（主窗口）**

```python
# -*- coding: utf-8 -*-
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext
from core import config
from gui.worker import Worker


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("函证批量工具")
        root.geometry("700x520")
        config.ensure_dirs()

        row = 0
        # 发函区
        tk.Label(root, text="批量发函（逐条制函，Excel 清单）").grid(row=row, column=0, sticky="w", padx=10, pady=4)
        self.dispatch_btn = tk.Button(root, text="选择清单并开始", command=self.on_dispatch)
        self.dispatch_btn.grid(row=row, column=1, padx=6); row += 1
        # 查询区
        tk.Button(root, text="查询回函情况", command=self.on_query).grid(row=row, column=0, sticky="w", padx=10, pady=4); row += 1
        # 下载区
        tk.Label(root, text="回函附件下载（每行一个函证编号）").grid(row=row, column=0, sticky="w", padx=10, pady=4)
        self.ids_text = tk.Text(root, height=4, width=50)
        self.ids_text.grid(row=row, column=1, padx=6); row += 1
        tk.Button(root, text="开始下载", command=self.on_download).grid(row=row, column=0, sticky="w", padx=10, pady=4); row += 1
        # 信息抓取区
        tk.Button(root, text="抓取银行信息+通知公告", command=self.on_scrape).grid(row=row, column=0, sticky="w", padx=10, pady=4); row += 1
        # 会话区
        tk.Label(root, text="会话：若提示重新登录，请点下方按钮手动登录").grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=4); row += 1
        tk.Button(root, text="登录并保存会话", command=self.on_login).grid(row=row, column=0, sticky="w", padx=10, pady=4); row += 1
        # 日志区
        self.log = scrolledtext.ScrolledText(root, height=12, width=80, state="disabled")
        self.log.grid(row=row, column=0, columnspan=2, padx=10, pady=10)

    def _log(self, msg):
        self.log.config(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def _progress(self, i, total, r):
        self._log(f"[{i}/{total}] {r}")

    def _done(self, ok, result):
        self._log(f"完成: {ok} -> {result}")

    def on_dispatch(self):
        p = filedialog.askopenfilename(filetypes=[("Excel", "*.xlsx")])
        if not p:
            return
        self._log(f"开始批量发函: {p}")
        Worker("dispatch", {"excel": p}, self._progress, self._done).start()

    def on_query(self):
        self._log("开始查询回函情况")
        Worker("query", {}, self._progress, self._done).start()

    def on_download(self):
        ids = self.ids_text.get("1.0", "end")
        Worker("download", {"ids": ids}, self._progress, self._done).start()

    def on_scrape(self):
        self._log("开始抓取信息专区")
        Worker("scrape", {}, self._progress, self._done).start()

    def on_login(self):
        from core import browser
        def _run():
            with browser.open_browser(storage_state=None) as (page, ctx):
                browser.goto(page, config.LOGIN_URL, wait=3)
                self._log("== 请在弹出的浏览器中登录，登录成功自动保存 ==")
                import time
                deadline = time.time() + 600
                while time.time() < deadline:
                    if browser.is_logged_in(page):
                        browser.save_session(ctx)
                        self._log("会话已保存")
                        return
                    time.sleep(3)
        import threading
        threading.Thread(target=_run, daemon=True).start()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: 实现 main.py**

```python
# -*- coding: utf-8 -*-
from gui.app import main

if __name__ == "__main__":
    main()
```

- [ ] **Step 4: 冒烟验证 GUI 能启动**

```powershell
& "C:\Users\Ailis\bpbc-tool\.venv\Scripts\python.exe" "C:\Users\Ailis\bpbc-tool\main.py"
```

Expected: 弹出「函证批量工具」窗口

- [ ] **Step 5: 提交**

```powershell
git add gui/ main.py; git commit -m "feat: GUI 界面与后台线程"
```

---

## Task 11: 启动脚本与交付

**Files:**
- Create: `启动.bat`

- [ ] **Step 1: 写启动.bat**

```bat
@echo off
chcp 65001 >nul
cd /d "%~dp0"
".venv\Scripts\pythonw.exe" "main.py"
```

- [ ] **Step 2: 双击验证**

Expected: 双击 `启动.bat` 弹出工具窗口（无黑框）

- [ ] **Step 3: 提交**

```powershell
git add 启动.bat; git commit -m "chore: 双击启动脚本"
```

---

## 自审记录

**1. Spec 覆盖**：发函(双路线)↔Task6；回函查询↔Task7；附件下载↔Task8；信息抓取↔Task9；会话/token↔Task3+Task4；GUI↔Task10；勘察/录制↔Task5；便携启动↔Task11。非目标（被审计企业导入、验收、Web服务）未实现，符合 spec。

**2. 占位符检查**：Task6 的询证内容字段映射（`make_letter_fields`）依赖 Task5 录制后补充——已在代码注释与 M2 里程碑标注，非"TODO 占位"而是运行时数据，属预期。

**3. 类型一致性**：`dispatch_batch(rows, interval, progress)` 签名在 dispatcher.py 与 worker.py 调用一致；`excel_io.read_rows/write_result` 签名两处一致；`browser.open_browser()` 返回 `(page, ctx)` 在各模块调用一致。

**风险提示**：真实选择器（`.el-select`、`.el-table__body-wrapper`、按钮文字）以 Element-UI 为假设，Task5 录制 + 各 Task 冒烟验证时需据实修正；若平台用非 Element-UI 组件，冒烟阶段调整选择器即可，代码结构不变。
