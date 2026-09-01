# Auto Bank-Confirmation — 项目代码设计归档

> 本归档面向后续开发者 / 其他 Agent：快速理解各板块职责、交互方式、关键机制与扩展入口。
> 最后更新：2026-08-19（对应图标修复后的稳定版本）

---

## 目录

1. [项目概览](#一项目概览)
2. [目录结构](#二目录结构)
3. [架构分层与数据流](#三架构分层与数据流)
4. [板块一：入口与启动（main.py / 启动.bat）](#四板块一入口与启动mainpy--启动bat)
5. [板块二：配置与路径（core/config.py）](#五板块二配置与路径coreconfigpy)
6. [板块三：浏览器封装（core/browser.py）](#六板块三浏览器封装corebrowserpy)
7. [板块四：会话逻辑（core/session.py）](#七板块四会话逻辑coresessionpy)
8. [板块五：Excel 读写与模板（core/excel_io.py）](#八板块五excel-读写与模板coreexcel_iopy)
9. [板块六：批量发函·逐条制函（core/dispatcher.py）](#九板块六批量发函逐条制函coredispatcherpy)
10. [板块七：批量制函（core/dispatcher.py 下半部）](#十板块七批量制函coredispatcherpy-下半部)
11. [板块八：回函查询（core/query.py）](#十一板块八回函查询corequerypy)
12. [板块九：批量下载（core/downloader.py）](#十二板块九批量下载coredownloaderpy)
13. [板块十：银行信息抓取（core/scraper.py）](#十三板块十银行信息抓取corescraperpy)
14. [板块十一：勘察与录制（core/recognizer.py）](#十四板块十一勘察与录制corerecognizerpy)
15. [板块十二：GUI（gui/app.py）](#十五板块十二guiguiapppy)
16. [板块十三：后台任务线程（gui/worker.py）](#十六板块十三后台任务线程guiworkerpy)
17. [板块十四：打包（build.py / spec / 分发）](#十七板块十四打包buildpy--spec--分发)
18. [板块十五：测试与勘察脚本](#十八板块十五测试与勘察脚本)
19. [关键机制速查](#十九关键机制速查)
20. [扩展指南：如何新增一个功能板块](#二十扩展指南如何新增一个功能板块)

---

## 一、项目概览

**用途**：银行函证区块链平台（https://bpbc.china-cba.net/）的本地自动化工具，替代人工在网页上逐条制函、回函查询、批量下载与银行信息抓取。

**技术栈**：
- **GUI**：customtkinter（Tkinter 封装，暖奶油单色主题）
- **浏览器自动化**：Playwright（sync API）+ 外置 Chromium
- **Excel**：openpyxl
- **打包**：PyInstaller（onedir + 浏览器外置）
- **测试**：pytest（纯逻辑层，不触网）

**核心原则**（贯穿全程）：
1. **只保存不提交**：制函/批量制函只点「保存」，函证保存为**待提交草稿**，绝不点击平台的「提交」按钮（实测确认的安全边界）。
2. **GUI 线程安全**：Worker 线程**只入队**（`ui_queue`），主线程轮询执行真正的控件更新。
3. **登录会话复用**：登录态存于 `data/session.json`（Playwright storage_state），任务启动前校验 token 有效期。
4. **增量优先**：批量下载、银行抓取均带增量缓存/状态，重复执行不重复劳动。
5. **分发纯净**：桌面分发版不含 `data/`（session.json 等敏感文件）、`output/`（真实业务数据）与勘察脚本。

---

## 二、目录结构

```
bpbc-tool/
├── main.py                 # 入口：DPI 声明 + 启动 GUI
├── build.py                # PyInstaller 打包脚本
├── 启动.bat                # 开发环境双击启动（venv pythonw）
├── requirements.txt        # 依赖清单
├── AutoBankConfirmation.ico# 程序图标（用户指定照片）
├── Transparent.ico         # 遗留：透明图标（已不使用，UI 用 Win32 隐藏）
├── core/                   # 业务核心（纯逻辑 + Playwright 交互）
│   ├── config.py           # 路径/常量/站点地图
│   ├── browser.py          # Playwright 唯一封装
│   ├── accounts.py         # 多账号注册表（账号→会话文件+模板绑定）
│   ├── session.py          # 会话/token 纯逻辑
│   ├── excel_io.py         # Excel 读写 + 三类模板生成
│   ├── dispatcher.py       # 逐条制函 + 批量制函（最复杂板块）
│   ├── query.py            # 回函情况查询
│   ├── downloader.py       # 批量下载（按公司归档 + 增量）
│   ├── scraper.py          # 银行信息抓取（增量）
│   └── recognizer.py       # 站点勘察 + 操作录制（开发辅助）
├── gui/
│   ├── app.py              # customtkinter 主界面（Tabview 布局）
│   └── worker.py           # 后台任务线程（任务分发 + 会话校验）
├── tests/                  # pytest：session / excel_io 纯逻辑测试
├── probe/                  # 勘察/验证脚本（一次性，可清理，不进分发）
├── data/                   # 运行时数据：session.json、accounts.json、sessions/、site_map.json、缓存、日志
├── output/                 # 任务结果：发函结果、回函情况、批量下载、银行信息
├── templates/              # 三类 Excel 模板
├── docs/                   # 设计文档（本文件 + 平台界面解析）
├── dist/                   # 打包产物（PyInstaller 输出）
└── build/                  # 打包中间目录
```

---

## 三、架构分层与数据流

```
┌────────────────────────── GUI 层 ──────────────────────────┐
│  gui/app.py  (界面、按钮、日志)                              │
│  gui/worker.py (后台线程: 读Excel→校验会话→调core→回调UI)     │
└──────────────┬────────────────────────────────────────────┘
               │ 依赖 core.*，不直接接触浏览器/Excel
┌──────────────▼──────────── 业务核心层 (core/) ──────────────┐
│  excel_io ──► dispatcher / query / downloader / scraper      │
│                    │                                         │
│                    ▼                                         │
│                browser.py (唯一 Playwright 封装)              │
└──────────────┬────────────────────────────────────────────┘
               │ Playwright CDP
┌──────────────▼─────────── 外部世界 ─────────────────────────┐
│  银行函证平台 (bpbc.china-cba.net)  外置 Chromium 浏览器       │
└────────────────────────────────────────────────────────────┘
```

**一次典型任务（如批量制函）的完整链路**：
1. 用户在 GUI 选模板 → 点「开始执行」
2. `gui/worker.py` 启动后台线程
3. Worker 读 Excel（`excel_io.read_rows` / `read_common_params`）
4. Worker 校验会话（`browser.session_status`）
5. Worker 打开浏览器（`browser.open_browser`）
6. Worker 调 `dispatcher.batch_make(page, rows, common, progress)`
7. dispatcher 用 `page` 与平台交互（进入批量制函窗口→填公共区→逐卡填充→保存）
8. 进度经 `progress` 回调 → `app._progress` → `ui_queue` → 主线程更新日志
9. 完成后 Worker 回调 `on_done`，界面显示统计

---

## 四、板块一：入口与启动（main.py / 启动.bat）

**文件**：`main.py`（30 行）

**职责**：
- `_set_dpi_aware()`：声明 DPI awareness（per-monitor → system → GDI 三级回退），**必须在创建任何窗口之前调用**，否则 Windows 位图拉伸导致窗口/图标模糊（用户系统 DPI=150% 时尤甚）。
- 然后 `from gui.app import main; main()`。

**注意**：
- `启动.bat` 用 `pythonw.exe` 无控制台启动，供开发环境使用；打包版用 exe。
- 模块级 import 顺序关键：DPI 声明必须早于 `gui.app` import。

---

## 五、板块二：配置与路径（core/config.py）

**文件**：`core/config.py`（52 行）

**职责**：全部路径常量 + 平台 URL + 模板路径 + 站点地图存取。

**关键设计——BASE_DIR 双模式**：
```python
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent   # 打包后 = exe 同级
else:
    BASE_DIR = Path(__file__).resolve().parents[1]     # 开发 = 项目根
```
所有 data/output/templates/browsers 均以 BASE_DIR 相对定位，因此**打包版与源码版共用同一套逻辑**，无需特殊分支。

**常量清单**（新增功能大概率需要在此加路径/URL）：
| 常量 | 说明 |
|---|---|
| `DATA_DIR` | data/（session.json、site_map、缓存、日志） |
| `OUTPUT_DIR` | output/（任务结果） |
| `BROWSERS_DIR` | 外置 Playwright 浏览器目录 |
| `ICON_FILE` | 程序图标（exe 级联图标） |
| `SESSION_FILE` / `TOKEN_FILE` | 登录会话 / 手动 token |
| `LOG_DIR` / `ATTACH_DIR` / `DOWNLOAD_DIR` | 日志 / 附件 / 批量下载归档根 |
| `DOWNLOAD_STATE_FILE` | 批量下载增量状态 |
| `SITE` / `LOGIN_URL` | 平台地址与登录页 |
| `TEMPLATES_DIR` + 三个模板常量 | 发函清单 / 批量制函 / 公司清单 |

**站点地图**：`load_site_map` / `save_site_map` 读写 `data/site_map.json`（勘察工具生成，当前功能未强依赖）。

---

## 六、板块三：浏览器封装（core/browser.py）

**文件**：`core/browser.py`（124 行）

**职责**：全项目**唯一**接触 Playwright 的模块。其它 core 模块只拿到 `page` 对象，不 import playwright。

**关键函数**：

| 函数 | 说明 |
|---|---|
| `_ensure_browser_path()` | 若 `browsers/` 外置目录存在则设 `PLAYWRIGHT_BROWSERS_PATH` 指向它（打包分发核心）；否则回退本机 ms-playwright |
| `open_browser(headless, storage_state, use_saved_session)` | 打开浏览器 yield `(page, ctx)`。三种会话来源：显式 storage_state / 已存 session.json / **干净会话**（登录专用，避免过期 token 触发平台跳转误判） |
| `goto(page, url, wait)` | 跳转 + 固定等待 + 关闭协议弹窗 |
| `dismiss_dialog(page)` | 连续关闭「已阅读并同意→下一步→关闭」引导弹窗 |
| `is_logged_in(page)` | URL 离开 `#/login` 且仍在本站 = 已登录（历史坑：微信登录跳转时 `page.evaluate` 会抛异常，故不用 localStorage 判断） |
| `session_status()` | 读 session.json 中 localStorage 的 `token`，解析 JWT exp，返回 `{status, remain_min}`（valid/expired/missing；解析异常不误判） |
| `_jwt_exp(token)` | base64url 解码 JWT payload 取 exp |
| `save_session(ctx)` | `ctx.storage_state(path=session.json)` |

**关键机制——登录会话**：
- 平台登录态 = **localStorage 的 `token`（JWT）**，非 Cookie。**约 5 分钟过期、活动续期**。
- `session_status()` 供 GUI 顶部显示登录状态、Worker 任务前校验、登录流程轮询。
- **登录必须用干净会话**（`use_saved_session=False`），否则过期 token 会让平台自动跳转，干扰登录检测。

---

## 七、板块四：会话逻辑（core/session.py）

**文件**：`core/session.py`（20 行）

**职责**：会话/token 的**纯逻辑**（不接触浏览器），便于 pytest 无网测试。

| 函数 | 说明 |
|---|---|
| `has_session()` | session.json 存在且非空 |
| `save_manual_token(token)` | 手动保存 token 到 token.txt（备用路径，GUI 当前主要走 storage_state） |
| `load_manual_token()` | 读取手动 token |

---

## 八、板块五：Excel 读写与模板（core/excel_io.py）

**文件**：`core/excel_io.py`（256 行）

**职责**：三套模板的生成 + 清单读取 + 结果写入。**模板字段是 dispatcher 读取字段的唯一事实来源**——改模板必须同步 dispatcher，反之亦然。

**三类模板**（模板文件都带「填写说明」sheet，字段注释即用户指南）：

| 模板 | 表头常量 | 用途 |
|---|---|---|
| 发函清单模板 `DISPATCH_HEADERS` | 项目名称/被审计企业/银行账号/银行名称/银行联行号/开户行名称/省/市/详细地址/内部备注/**询证开始日期**/**询证结束日期**/函证模板 | 逐条制函 |
| 批量制函模板 `BATCH_MAKE_HEADERS` | 同前 10 列 + **询证基准日**（无开始/结束日期） | 批量制函 |
| 公司清单模板 | 仅「公司名称」列 | 批量下载按公司筛选 |

**关键函数**：
| 函数 | 说明 |
|---|---|
| `write_dispatch_template / write_batch_make_template / write_company_template` | 生成带样式+示例行+说明页的模板 |
| `read_rows(path, sheet_name)` | 读取「发函清单」sheet（**显式指定 sheet 名**，避免用户最后激活了别的 sheet 导致 `wb.active` 读错；找不到回退第一个 sheet）→ `list[dict]` |
| `read_common_params(path)` | 读取「批量制函参数」sheet（回函地址/联系人/电话/邮箱/传真/邮编 + 经办人姓名/职务/电话） |
| `read_company_list(path)` | 读取「公司清单」sheet → `list[str]` |
| `write_result(path, headers, rows)` | 通用结果写表（发函结果/回函情况/批量制函结果/银行信息） |

**注意**：`EXAMPLE_ROW` 和 `DISPATCH_FIELD_NOTES` 是**示例业务数据**——分发前需确认不含真实敏感信息（当前示例行为虚构的"示例项目…"项目）。

---

## 九、板块六：批量发函·逐条制函（core/dispatcher.py）

**文件**：`core/dispatcher.py`（766 行，全项目最复杂板块，分两大功能）

**逐条制函（dispatch_single）——平台交互流程**：
```
#/confirm/list
  → 点「函证制作」
  → 表单：
     项目名称      普通下拉（点输入框→点 LI 选项，不输入过滤）
     被审计企业    表格模态（搜索→查询→点行 radio→弹窗内确定）
     银行账号      文本输入
     银行联行号/省/市  选银行后自动带出（省/市联动：先省后市）
     开户行/详细地址/内部备注  文本
     函证模板      单选（格式一/二/验资）
     询证日期      日历选择（审计年度区间，必填）
  → 下一步/下一页 → 弹窗确定
  → 滚动到底 → 点「保存」（不提交！）
  → 验证错误提示 → 点「返回」→ 下一行
```

**关键辅助函数**（新增制函类功能时的复用基础）：
| 函数 | 说明 |
|---|---|
| `_wait_for(page, locator, timeout)` | **条件等待元素出现**（替代固定 sleep，更快更稳）。本项目性能优化的核心——凡是"等页面加载"的地方都应优先用它 |
| `_fill_text / _fill_label` | 按 placeholder / 表单 label 填文本框（readonly 跳过） |
| `_select` | 普通/可过滤下拉：点输入框→直点匹配项；失败则输入过滤再点；再失败记 warning |
| `_select_company` | 被审计企业表格模态（搜索→查询→radio→弹窗内确定） |
| `_pick_date` | 日期选择：优先直接输入（非 readonly）→ 失败走日历导航（年→月→日）→ 关面板 → 验证有值 |
| `_click_in_visible_dialog` | 只在可见弹窗/面板（`.el-dialog/.el-drawer/.el-picker-panel`）内点文本按钮，避免误碰表单 |
| `_dismiss_rules_dialog` | 精确关闭「银行业务规则」弹窗（只在含"规则"字样的弹窗内点按钮） |
| `_click_button` | 鲁棒文本按钮点击（不预先按 Escape，遍历可见匹配项） |
| `_verify_fields` | 回读验证关键字段，防"假成功" |
| `_dump_buttons` | 诊断用：导出页面全部按钮文本 |

**逐条制函入口**：`dispatch_batch(page, rows, interval, progress)` → 循环 `dispatch_single`，结果写 `output/发函结果_*.xlsx`。

---

## 十、板块七：批量制函（core/dispatcher.py 下半部）

**批量制函（batch_make）**：一窗口多函证（`#/confirm/batchMake`），与逐条制函共用表单元素但**走 ID 定位**（Element UI v-for 数组结构）。

**字段 ID 映射**（平台 DOM 结构，重要）：
- 公共区（每批次一次）：`BM_COMMON_IDS`，如 `#feelbackAddress`、`#operator`、`#operatorPhone`
- 卡片区（第 i 张卡）：`BM_CARD_IDS`，选择器 `#confirmArray.{i}.{field}`，如 `#confirmArray.0.projectId`

**核心流程**：
```
#/confirm/list
  → JS 点「批量制函」→ 弹窗点「确定」
  → 填公共区（回函信息 + 经办人信息，来自模板「批量制函参数」sheet）
  → 逐卡：
     第0卡直接填；之后每卡先 JS 点「新增」再填
     卡片填充: projectId(下拉) → enterpriseName(弹窗) → confirmationAccount
              → bankName(下拉,带出联行号/省市) → cnaps → openBank
              → addressProvince → addressCity(联动,先省后市) → addressDetail
              → 内部备注(卡片容器内 placeholder 定位) → confirmDate(日期)
              → 询证信息「全选」checkbox
  → 每卡填完用 page.evaluate 回读关键字段值，防"假成功"（空数据标失败）
  → 全部卡填完 JS 点「保存」→ 循环点「确定」→ 收集 .el-message--error 错误提示
  → 返回列表
```

**分批机制**：平台单窗口卡片上限 **20 张**（实测）。`batch_make` 以 `BATCH_SIZE=20` 切分，每批独立「进入→填→保存→返回」，结果合并写 `output/批量制函结果_*.xlsx`。

**保存语义**：只点「保存」= 待提交草稿（实测确认）。平台窗口另有独立「提交」按钮，本函数**永不点击**。

---

## 十一、板块八：回函查询（core/query.py）

**文件**：`core/query.py`（64 行）

**职责**：函证管理页按状态筛选，抓取列表数据导出 Excel。

**流程**：`query_to_excel` 遍历状态（默认 `待回函/已回函`）→ `query_reply`：
1. `#/confirm/list` 页面 → 点开状态筛选下拉 → 选状态 → 点「查询」
2. 等表格渲染 → `eval_on_selector_all` 抓取全部行（每行各 td 文本）
3. 结果写 `output/回函情况_*.xlsx`（状态 + 行文本）

**注意**：当前实现只抓**当前页**（未翻页）。若平台列表分页，需扩展翻页逻辑（参考 downloader 的 `_has_next_page/_next_page`）。

---

## 十二、板块九：批量下载（core/downloader.py）

**文件**：`core/downloader.py`（341 行）

**职责**：按公司清单逐个筛选→勾选→批量下载 ZIP→按公司归档→**增量标记**。

**主流程 `batch_download_by_company`**（每家公司）：
```
1. 点「重置」清空筛选区
2. 公司名称筛选（el-select：点开→输入搜索→匹配/包含匹配）
3. 点「查询」
4. 跨页收集函证编号 + 勾选所有行 checkbox（循环 ≤200 页保护）
5. 增量判断：download_state.json 中该公司的已下载 ids；全部已下则「跳过」
6. 点「批量下载」→ expect_download 捕获 ZIP → save_as 到公司目录
7. 解压 ZIP 到公司目录（失败保留原 zip）
8. 更新 state：{公司: {ids: 全部编号, last_download: iso时间}}
```

**关键函数**：
| 函数 | 说明 |
|---|---|
| `_js_click(page, text)` | JS 点击可见文本（兼容 SPAN.operaBtn 等非 button 元素）——批量制函/下载共用的模式 |
| `_select_company_filter` | 筛选区公司名称下拉（支持精确 + 包含匹配） |
| `_read_rows` | 抓当前页表格行 → dict（列序硬编码 `heads`，平台列变动需同步） |
| `_count_checked / _check_all_rows` | 统计/勾选当前页所有行 checkbox |
| `_has_next_page / _next_page / _page_count` | el-pagination 翻页工具（可复用到 query/scraper） |
| `_download_batch` | `page.expect_download` 捕获下载 → save_as |
| `_load_state / _save_state` | 增量状态持久化 |

---

## 十三、板块十：银行信息抓取（core/scraper.py）

**文件**：`core/scraper.py`（279 行）

**职责**：信息专区银行信息（`#/informationZone/bankInfo`）抓取，含业务规则原文与增量更新。

**两种模式**：
- `scrape_bank_info(page, max_rows)`：**全量**（首次初始化）——每页逐行点「查看」进详情页抓业务规则原文 → go_back 返回。
- `scrape_bank_info_incremental(page, max_rows)`：**增量**——对比 `data/bank_info_cache.json` 中每银行的「更新时间」，未变则复用缓存规则，变化/新增才重抓详情。

**缓存**：`BANK_CACHE_FILE = data/bank_info_cache.json`，结构 `{银行名称: {更新时间, 业务规则}}`。

**表头**：`BANK_HEADERS = [银行名称, 支持格式, 支持范围, 业务处理时间, 银行类型, 更新时间, 业务规则]`。

**注意**：列表行与 fixed-right 操作列通过**行索引**对应（`.el-table__fixed-right tbody tr` 的 nth(idx)），分页/行数变化会影响——这是本模块最脆弱点，改动平台布局时需回归。

---

## 十四、板块十一：勘察与录制（core/recognizer.py）

**文件**：`core/recognizer.py`（67 行）

**职责**：开发辅助——抓页面结构快照、生成站点地图、录制人工操作步骤。**不参与运行时功能**。

| 函数 | 说明 |
|---|---|
| `snapshot(page)` | 抓当前页按钮/输入框/body 文本 |
| `build_site_map(page)` | 按已知路由抓各页生成 `site_map.json` |
| `record_dispatch_steps(page)` | 录制模式：用户手动走制函，每 3 秒快照一次，控制台输 done 结束，去重保存关键帧到 `RECORDED_STEPS_FILE` |

---

## 十五、板块十二：GUI（gui/app.py）

**文件**：`gui/app.py`（约 710 行）

**职责**：customtkinter 主界面。暖奶油单色主题（excel-set 风格），Tabview 布局。

**配色与常量**：`BG/SURF/ACC/ACC_H/TEXT/SUB/BORDER/INPUT`（暖灰奶油色），`LOG_PREFIX` 日志前缀（无彩色符号：`完成，/失败，/提示，/进度 n/total，`）。

**核心结构**：
- `FUNCTIONS` 列表：**功能注册表**（见"扩展指南"）——每项 = {nav, tab, title, desc, template?, action, handler}。第 1 项「登录并保存会话」persistent 常驻顶栏，其余为 tab。
- `TEMPLATE_FUNCS`：两步功能（选模板→执行）的模板路径映射。
- `MULTI_FUNCS / MULTI_BTN_LABELS / MULTI_TEMPLATE_INFO`：多账号制函 tab 的功能映射（显示名→功能键=accounts 模板键=Worker task 名）。
- `App.__init__`：标题（`title("")` 不显示程序名）→ 图标处理 → 字体 → 控件状态字典 → `ui_queue` → 构建顶栏/内容/日志 → `_poll_ui` 轮询。

**窗口图标三件套**（图标专题的最终方案）：
1. `root.title("")` —— 标题栏不显示程序名称
2. `_hide_titlebar_icon()` —— **关键：hwnd 必须是 `GetParent(root.winfo_id())`（真正顶层 TkTopLevel），而非 winfo_id（子窗口）**。对顶层：`SetClassLongPtrW` 类图标置 NULL（防回退显示 exe 图标）→ `LoadImageW` 加载 `AutoBankConfirmation.ico` 照片 → `WM_SETICON(ICON_BIG, hicon)` 设任务栏图标 → `WM_SETICON(ICON_SMALL, 0)` 移除标题栏图标。
3. `after(100/500/1500)` 多重保险，防 Tk 之后覆盖。

**线程安全模型**：
- Worker 线程 → `self.ui_queue.put((fn, args))`
- 主线程 `_poll_ui()` 每 100ms `get_nowait()` 循环执行
- 所有 UI 更新函数（`_log_impl` 等）只由主线程调用

**控件辅助**：
- `_button`：统一按钮样式（primary/secondary），返回按钮并把 fg/hover 存 `btn._fg/_hov` 供 `_set_enabled` 切换
- `_set_enabled`：禁用态 = INPUT 底 + SUB 字
- `_refresh_session`：调 `browser.session_status()` 更新顶栏登录状态（<5 分钟显示将过期）

**功能处理**：`on_*` 方法统一模式：校验模板已选 → `_log` → `Worker(task, params, on_progress, on_done).start()`。

**登录流程**（`on_login`）：
```
干净会话打开浏览器 → goto 登录页 → 后台线程轮询：
  page.evaluate 读 (location.href, localStorage.token)   ← SPA hash 路由下 page.url 不实时同步，必须 evaluate
  检测到 token 且不在 #/login → 调 browser.save_session(ctx) → 刷新 UI
超时 10 分钟 → 报错
```

**多账号制函 tab**（`_build_multi_tab`，单账号各 tab 完全不动）：
- 账号列表（`_refresh_multi`）：每行 = 状态点(●已登录/○已过期/○未登录，`browser.session_status(账号会话文件)`) + 账号名 + 三个模板绑定按钮(发函清单/批量制函/公司清单) + 绑定路径标签 + 删除按钮
- 添加账号（`on_add_account` → `_login_account_worker`）：`accounts.add_account(name)` → 干净会话打开浏览器 → 轮询检测 token → 成功后 `ctx.storage_state(path=账号会话文件)` 直接保存（不走 `browser.save_session`，它写默认文件）
- 绑定模板（`_bind_multi_template`）：filedialog 选 xlsx → `accounts.set_template(name, func_key, path)` → 刷新
- 一键全部开始（`on_multi_start`）：按所选功能遍历账号——模板未绑定→跳过提示；会话非 valid→跳过提示；有效则 `Worker(task, {"excel":模板,"account":name}, prog, done, account=name)` 并行启动
- 回调包装（`_acct_callbacks`）：进度/完成日志带 `[账号名]` 前缀

---

## 十六、板块十三：后台任务线程（gui/worker.py）

**文件**：`gui/worker.py`（92 行）

**职责**：`Worker(threading.Thread)` 后台执行任务，避免阻塞 GUI。

**多账号支持**：`Worker.__init__` 增加 `account: str | None = None` 参数。`_session_file()` 在 account 指定时返回 `accounts.account_session_file(account)`；`_open_browser()` 多账号时以 `browser.open_browser(storage_state=str(session_file))` 打开（独立会话），单账号保持默认行为。`_check_session(session_file)` 将账号会话文件透传给 `browser.session_status`。

**任务分发表**（新增功能在此加 elif 分支）：

| task 名 | 前置 | 执行 |
|---|---|---|
| `dispatch` | 读发函清单，校验含「询证开始/结束日期」列 | `dispatcher.dispatch_batch` |
| `batch_make` | 读批量制函清单（含「询证基准日」列）+ 公共参数 sheet | `dispatcher.batch_make` |
| `query` | — | `query.query_to_excel` |
| `batch_download` | 读公司清单 | `downloader.batch_download_by_company` |
| `scrape` | — | `scraper.scrape_bank_info` |

**`_check_session()`**：所有需登录任务启动前调用，missing/expired 抛 `RuntimeError` 阻止任务并提示重新登录。

**线程约定**：`run()` 内所有 UI 输出必须经 `on_progress/on_done` 回调（它们在 app 层经 ui_queue 转主线程）；Worker 自身绝不直接改控件。

---

## 十七、板块十四：打包（build.py / spec / 分发）

**文件**：`build.py`（33 行）

**打包参数**：
```
main.py --onedir --windowed
--name 'Auto Bank-Confirmation'
--icon AutoBankConfirmation.ico
--collect-all playwright / customtkinter / openpyxl   # 含 node driver 与主题资源
--add-data 'templates→templates'                      # 模板外置到 exe 同级
--exclude-module pytest/numpy/pandas/matplotlib/scipy/PIL/lxml/sqlite3  # 减体积
--clean --noconfirm
```

**分发部署**（每轮打包后的标准动作）：
1. 清 `build/ dist/` → 跑 `build.py`
2. 向 dist 补：`templates/`、`AutoBankConfirmation.ico`、`使用说明.txt`、**外置浏览器** `browsers/chromium-1234 + .links`（从 `%LOCALAPPDATA%\ms-playwright` 复制）
3. 删旧桌面版 → 复制 dist → 桌面 `Auto Bank-Confirmation\`
4. 启动验证 → git commit

**运行时路径适配**（`config.py` frozen 分支 + `browser._ensure_browser_path`）保证打包版找得到模板/浏览器/图标。

**遗留 spec 文件**：`Auto Bank-Confirmation.spec` / `函证批量工具.spec` 为历史 PyInstaller 生成物，当前以 build.py 为准。

---

## 十八、板块十五：测试与勘察脚本

**tests/**（pytest，6 个用例全过，纯逻辑不触网）：
- `conftest.py`：把项目根插入 sys.path（测试须在 `bpbc-tool` 目录下运行 `pytest tests/ -q`，裸 `pytest -q` 会因 rootdir 收集卡住）
- `test_session.py`：session 模块 token 存取、has_session
- `test_excel_io.py`：read_rows / write_result / 缺文件

**probe/**（一次性勘察脚本，48 个）：`batch_make_*`（批量制函各环节 DOM 探针）、`batch_download_map*`（下载流程映射）、`bank_*`（银行信息抓取）、`login_*`（登录诊断）、`gui_smoke.py`（GUI 冒烟测试，10 条断言）等。**不进分发**。

**data/tmp_*.py 与 data/login_*_diag.py**：临时调试脚本，运行产物，可清理。

---

## 十九、关键机制速查

| 机制 | 位置 | 一句话 |
|---|---|---|
| 登录态 = localStorage JWT | browser.py | 5 分钟过期、活动续期；session.json 持久化 |
| 登录检测用 page.evaluate | gui/app.py on_login | SPA hash 路由下 page.url 不实时同步 |
| 干净会话登录 | browser.open_browser | use_saved_session=False 防过期 token 干扰 |
| 多账号注册表 | core/accounts.py | accounts.json：账号→会话文件+三功能模板绑定 |
| 多账号独立会话 | browser.session_status(session_file) | 每账号 data/sessions/<名>.json，互不覆盖 |
| 多账号并行 | gui/app.py on_multi_start | 每账号独立 Worker + 独立 context，一键全部开始 |
| GUI 线程安全 | gui/app.py ui_queue + _poll_ui | Worker 只入队，主线程轮询 |
| 条件等待替代 sleep | dispatcher._wait_for | 元素可见即继续，性能与稳定性双赢 |
| 批量制函分批 20 | dispatcher.batch_make | 平台单窗口卡片上限 |
| 只保存不提交 | dispatcher | 不点平台「提交」，安全边界 |
| 增量下载 | downloader + download_state.json | 已下 ids 记录，全下则跳过 |
| 增量抓取 | scraper + bank_info_cache.json | 按更新时间复用缓存规则 |
| hwnd = GetParent(winfo_id) | gui/app.py 图标处理 | winfo_id 是子窗口，图标消息要发顶层 |
| DPI 声明 | main.py | 建窗前调用，防 150% 缩放下模糊 |

---

## 二十、扩展指南：如何新增一个功能板块

给其他 Agent / 开发者的**最小步骤**。以新增「导出回函明细表」为例（假设平台已有对应页面）。

### 步骤 1：core 层实现（以 query.py 为模板）
- 在 `core/` 新建或扩展模块，接收 `page` 参数，返回结果；涉及页面抓取用 `browser.goto` + `eval_on_selector_all`，等待用 `dispatcher._wait_for` 模式。
- 需要 Excel 结果 → 复用 `excel_io.write_result`。

### 步骤 2：注册到 GUI（改 gui/app.py）
在 `FUNCTIONS` 列表末尾加一项：
```python
{
    "nav": "导出回函明细",
    "tab": "导出回函明细",
    "title": "导出回函明细",
    "desc": "……",
    "action": "开始执行",
    "handler": "on_export_detail",      # App 上新增同名方法
},
```
无模板项 → 不带 `"template"` 键（按钮区直接渲染执行按钮）；有模板 → 带 `"template"` 键并同步加 `TEMPLATE_FUNCS` 映射。

### 步骤 3：App 加处理方法（gui/app.py）
```python
def on_export_detail(self):
    self._log("开始导出回函明细")
    Worker("export_detail", {}, self._progress, self._done).start()
```

### 步骤 4：Worker 加分支（gui/worker.py）
```python
elif self.task == "export_detail":
    _check_session()
    with browser.open_browser() as (page, ctx):
        result = query.export_detail(page)   # 或新模块
```

### 步骤 5：验证
- 纯逻辑进 `tests/`（不触网）
- 交互逻辑先 `probe/` 写小探针验证选择器，再集成
- `probe/gui_smoke.py` 若涉及布局改动需同步
- 打包：清 dist → `python build.py` → 补模板/ico/说明/浏览器 → 复制桌面 → 启动验证

### 步骤 6：注意
- **绝不点平台「提交」**（延续只保存不提交原则，除非需求明确要求提交）
- 新页面先跑 `recognizer.snapshot` 或 probe 探针确认 DOM
- 涉及下载 → 参考 `downloader` 的 `expect_download` 模式
- 涉及分页 → 复用 `_has_next_page/_next_page`
- 敏感数据（session.json、真实业务数据）绝不进分发版

---

*归档完成。修改代码前，建议先读对应板块的小节 + 关键机制速查表。*
