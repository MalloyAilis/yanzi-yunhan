# Auto Bank-Confirmation — 项目代码设计归档

> 本归档面向后续开发者 / 其他 Agent：快速理解各板块职责、交互方式、关键机制与扩展入口。
> 最后更新：2026-09-29（API 直连 core/api.py + core/sm4.py、token 自动续期；删除待提交函证、断开登录、打开网站；取消并行发函；函证状态页 + core/status_manager.py；core/compat.py 兼容性自检（前端/写入契约 + 登录写入自检，顶栏提示）；逐条制函亦走 API + 制函方式切换；批量制函容错 + 失败行标红原模板；**银行信息改接口抓取（增量 + 联行号双表 + 规则原文保留排版）**；**移除模板管理（模板即 templates/ 下 xlsx）**；**顶栏会话分段控件（登录 + ▾）+ 刷新图标按钮**；与当前代码同步）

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
17. [板块十四：打包（build.py / 分发）](#十七板块十四打包buildpy--分发)
18. [板块十五：测试与冒烟脚本](#十八板块十五测试与冒烟脚本)
19. [板块十六：函证状态管理（core/status_manager.py）](#十九板块十六函证状态管理corestatus_managerpy)
20. [板块十七：平台兼容性自检（core/compat.py）](#二十板块十七平台兼容性自检corecompatpy)
21. [关键机制速查](#二十一关键机制速查)
22. [扩展指南：如何新增一个功能板块](#二十二扩展指南如何新增一个功能板块)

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
├── core/                   # 业务核心（纯逻辑 + Playwright 交互）
│   ├── config.py           # 路径/常量/站点地图
│   ├── browser.py          # Playwright 唯一封装
│   ├── accounts.py         # 多账号注册表（账号→会话文件+模板绑定）
│   ├── session.py          # 会话/token 纯逻辑（含断开登录 clear_session）
│   ├── excel_io.py         # Excel 读写 + 三类模板生成 + 失败行标红
│   ├── dispatcher.py       # 逐条制函 + 批量制函（浏览器 DOM 路径）
│   ├── query.py            # 回函情况查询
│   ├── downloader.py       # 批量下载（按公司归档 + 增量）
│   ├── scraper.py          # 银行信息抓取（接口 + 增量 + 联行号）
│   ├── api.py              # 平台 API 直连（逐条/批量制函、续期、查询、删除、登出、详情取参、默认回函）
│   ├── compat.py           # 平台兼容性自检（前端指纹/密钥核对，启动时自动）
│   ├── status_manager.py   # 函证状态管理（引用制作时参数/平台详情，增量输出）
│   ├── sm4.py              # 纯 Python SM4-ECB/PKCS7（账号加密，无第三方依赖）
│   ├── recognizer.py       # 站点勘察 + 操作录制（开发辅助）
│   └── template_manager.py # 模板目录扫描（templates/ 下 xlsx 即模板，去注册制）
├── gui/
│   ├── app.py              # customtkinter 主界面（分组 Tabview 布局）
│   └── worker.py           # 后台任务线程（任务分发 + 会话校验）
├── tests/                  # pytest：session/excel_io/template_manager/status_manager/compat 纯逻辑测试
├── probe/                  # gui_smoke.py 冒烟测试 + l3_*/probe_* 联调脚本
├── data/                   # 运行时数据：session.json、accounts.json、sessions/、缓存、日志
├── output/                 # 任务结果：发函结果、回函情况、批量下载、银行信息
├── templates/              # 制函模板：把 xlsx 放此即被识别（无需注册）
├── docs/                   # 设计文档（本文件 + 开发档案 + 平台界面解析）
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

**文件**：`core/config.py`（56 行）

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
| `DATA_DIR` | data/（session.json、accounts.json、sessions/、缓存、日志） |
| `OUTPUT_DIR` | output/（任务结果） |
| `BROWSERS_DIR` | 外置 Playwright 浏览器目录 |
| `ICON_FILE` | 程序图标（exe 级联图标） |
| `SESSION_FILE` / `TOKEN_FILE` | 登录会话 / 手动 token |
| `SESSIONS_DIR` / `ACCOUNTS_FILE` | 多账号独立会话目录 / 多账号注册表（账号→会话文件+模板绑定） |
| `RECORDED_STEPS_FILE` | 操作录制帧保存（recognizer 使用） |
| `LOG_DIR` / `ATTACH_DIR` / `DOWNLOAD_DIR` | 日志 / 附件 / 批量下载归档根 |
| `DOWNLOAD_STATE_FILE` | 批量下载增量状态 |
| `SITE` / `LOGIN_URL` | 平台地址与登录页 |
| `TEMPLATES_DIR` + 三个模板常量 + `MANAGED_TEMPLATES_DIR` | 模板目录 / 发函清单·批量制函·公司清单 / 同 `templates/`（模板即此目录下 xlsx，无需注册） |
| `SM4_KEY` | 批量制函接口的账号加密密钥（**来自前端 bundle，公开、可轮换**；换版失效时切浏览器模式） |

**站点地图**：`load_site_map` / `save_site_map` 读写 `data/site_map.json`（勘察工具生成，当前功能未强依赖）。

---

## 六、板块三：浏览器封装（core/browser.py）

**文件**：`core/browser.py`（122 行）

**职责**：全项目**唯一**接触 Playwright 的模块。其它 core 模块只拿到 `page` 对象，不 import playwright。

**关键函数**：

| 函数 | 说明 |
|---|---|
| `_ensure_browser_path()` | 若 `browsers/` 外置目录存在则设 `PLAYWRIGHT_BROWSERS_PATH` 指向它（打包分发核心）；否则回退本机 ms-playwright |
| `open_browser(headless, storage_state, use_saved_session)` | 打开浏览器 yield `(page, ctx)`。三种会话来源：显式 storage_state / 已存 session.json / **干净会话**（登录专用，避免过期 token 触发平台跳转误判）。**视口自适应**：`no_viewport=True` + `--start-maximized`，不写死 viewport——有显示缩放的机器上写死视口会被等比放大超出屏幕导致页面被裁 |
| `goto(page, url, wait)` | 跳转 + 固定等待 + 关闭协议弹窗 + `_fit_page` 溢出自适应 |
| `_fit_page(page)` / `_FIT_JS` | 页面横向溢出兜底：整页内容宽于视口超 8px 时对 `<html>` 施加等比 `zoom`（限 0.6~1.0）使全页入框，右侧按钮不再被挤出屏幕；zoom 后 scrollWidth 同步回落。异常静默吞掉，绝不影响业务流程 |
| `dismiss_dialog(page)` | 连续关闭「已阅读并同意→下一步→关闭」引导弹窗 |
| `is_logged_in(page)` | URL 离开 `#/login` 且仍在本站 = 已登录（历史坑：微信登录跳转时 `page.evaluate` 会抛异常，故不用 localStorage 判断） |
| `session_status()` | 读 session.json 中 localStorage 的 `token`，解析 JWT exp，返回 `{status, remain_min}`（valid/expired/missing/**invalid**——文件损坏/不可读时返回 invalid，不误判为已登录） |
| `_jwt_exp(token)` | base64url 解码 JWT payload 取 exp |
| `save_session(ctx)` | `ctx.storage_state(path=session.json)` |

**关键机制——登录会话**：
- 平台登录态 = **localStorage 的 `token`（JWT）**，非 Cookie。**约 5 分钟过期、活动续期**。
- `session_status()` 供 GUI 顶部显示登录状态、Worker 任务前校验、登录流程轮询。
- **登录必须用干净会话**（`use_saved_session=False`），否则过期 token 会让平台自动跳转，干扰登录检测。

---

## 七、板块四：会话逻辑（core/session.py）

**文件**：`core/session.py`（32 行）

**职责**：会话/token 的**纯逻辑**（不接触浏览器），便于 pytest 无网测试。

| 函数 | 说明 |
|---|---|
| `has_session()` | session.json 存在且非空 |
| `save_manual_token(token)` | 手动保存 token 到 token.txt（兜底路径，GUI 当前主要用 storage_state） |
| `load_manual_token()` | 读取手动 token |
| `clear_session(session_file=None)` | **断开登录**：删除会话文件（含 token）；缺省用 session.json |

---

## 八、板块五：Excel 读写与模板（core/excel_io.py）

**文件**：`core/excel_io.py`（255 行）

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
| `mark_failed_rows(path, failed_values, ...)` | 按「银行账号」把失败行**整行标红**，非失败行清除红字；**直接改原模板**（制函后自动调用） |

**注意**：`EXAMPLE_ROW` 和 `DISPATCH_FIELD_NOTES` 是**示例业务数据**——分发前需确认不含真实敏感信息（当前示例行为虚构的"示例项目"）。

---

## 九、板块六：批量发函·逐条制函（core/dispatcher.py）

**文件**：`core/dispatcher.py`（777 行，全项目最复杂板块，分两大功能）

**注**：逐条制函除本文件的 DOM 路径外，亦支持 **API 直连**（`api.dispatch_make`）：每行提交 1 条，日期用「询证开始/结束日期」，公共区按项目取平台默认（`getDefaultFeedbackContacts`）；GUI 用「制函方式」切换。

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

**API 直连路径（L3，推荐）**：`core/api.py` 的 `batch_make(rows, common, session_file, progress, log)` 跳过 DOM 自动化，直接调平台接口：
- 鉴权：请求头 `Authorization: <token>`（token 取自会话文件，支持自动续期）
- 加密：银行账号 → `#ENC# + SM4-ECB/PKCS7`（`core/sm4.py`），密钥来自前端 JS（见下）
- 接口：`POST /api/v1/confirm/office/batchApply`，`confirmationSysStatus=010`（仍只保存待提交，不提交）
- ID 解析（带缓存）：项目 `project/getDropDown`、企业 `accountingSystem/selectCompany`、银行 `bankSystem/getBankListWithRule`、联行号 `cnapsManage/getCnaps`、省市（`system/dictionary` 或 `confirm/office/getBankInfo`）
- 请求体结构：公共区字段（回函信息 + 经办人）平铺 + `applyItemVoList[]`（每条含 `authPayAccount` 密文、`enterpriseId`、`projectId`、`bankId`、`cnaps`、`addressProvince/City`、`list[16 类询证全选]`）
- 速度：实测量级 **0.24s/条**（L1 约 25s/条），且无下拉交互类 bug
- 回退：GUI「制函方式」选「浏览器模拟」即走本板块的 L1 路径

**SM4 密钥说明**：密钥硬编码在前端 bundle（公开、非机密；ECB 确定性加密）；前端换版可能轮换密钥，届时 API 路径失败，切回「浏览器模拟」即可（由前端自行加密）。

**token 自动续期**：`api.ensure_token` 在会话无效/过期时调 `POST /api/v1/token/refresh`（响应头 `Authorization` 取新 token 并写回会话文件），免去频繁重登录；刷新失败才提示重新登录。

**查询/删除函证**：`api.list_confirmations(status='010')` 查待提交列表；`api.delete_confirmation(serial)` 调 `POST /api/v1/confirm/office/delete`（参数 `{upstreamEventSerialNo}`，单条）删除。仅对可删除状态（待提交）有效。

**登出**：`api.logout()` 尽力而为调 `POST /api/logout/v1`；本地清理由 `session.clear_session` 完成（GUI 顶栏「断开登录」）。

**容错（整批被拒→逐条剔除）**：一批被服务端一次性拒绝时，`api.batch_make` 自动**改为逐条提交**：能过的过、"过不去"（填不完整/不合格）的条目**剔除并记录失败原因**，其余继续；只有**全部条数都失败**才抛 `api.ApiError`。

**自动回退 L1**：`gui/worker.py` 捕获 `api.ApiError` 后自动改走浏览器模式（避免平台换 SM4 key 后不可用；因仅"全部失败"才触发，不会重复制函）。

**失败行标红**：制函结束后，`Worker` 调 `excel_io.mark_failed_rows` 把失败行在**原模板**中整行标红（成功行清除红字），日志提示「已在模板中标红 N 行失败项」。

---

## 十一、板块八：回函查询（core/query.py）

**文件**：`core/query.py`（65 行）

**职责**：函证管理页按状态筛选，抓取列表数据导出 Excel。

**流程**：`query_to_excel` 遍历状态（默认 `待回函/已回函`）→ `query_reply`：
1. `#/confirm/list` 页面 → 点开状态筛选下拉 → 选状态 → 点「查询」
2. 等表格渲染 → `eval_on_selector_all` 抓取全部行（每行各 td 文本）
3. 结果写 `output/回函情况_*.xlsx`（状态 + 行文本）

**注意**：当前实现只抓**当前页**（未翻页）。若平台列表分页，需扩展翻页逻辑（参考 downloader 的 `_has_next_page/_next_page`）。

---

## 十二、板块九：批量下载（core/downloader.py）

**文件**：`core/downloader.py`（332 行）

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

**文件**：`core/scraper.py`（274 行）

**职责**：银行信息（`#/informationZone/bankInfo`）抓取。**默认走接口**（快），失败回退浏览器 DOM。

**接口抓取**（`scrape_bank_info_api`，worker 默认）：
- 列表：`GET /api/v1/openInfo/bankInfo/list`（分页，total≈137）
- 规则原文：`GET /api/v1/openInfo/bankInfo/detail?contentId=<id>&businessType=0` → `contentText`（**base64 → URL 编码 HTML**）→ `_decode_rule` 解码：`<p>/<br>/<li>/<td>` → 换行/项目符号/分隔，折叠行内空白，**保留段落排版**
- 联行号：`GET /api/v1/cnapsManage/getCnaps?bankId=`（**分页取全**）
- **增量**：缓存 `data/bank_info_cache.json` 结构 `{银行名称: {更新时间, cnaps, 业务规则}}`；按「更新时间」复用，未变不重取；取数失败自动**续期重试**一次。

**字段映射**（与页面一致）：银行名称 `bankName`、支持格式 `formatType`（`2,3`→`格式二,验资业务`）、支持范围 `supportContent`、业务处理时间 `isSevenDays`→`7*24`/`非7*24`、银行类型 `bankType`、更新时间 `lstModiTime`、业务规则 = 详情原文。

**输出（固定文件名，原地更新）**：
- `output/银行信息.xlsx`：`银行名称 | 支持格式 | 支持范围 | 业务处理时间 | 银行类型 | 更新时间 | 业务规则`（业务规则列自动换行 + 加宽）
- `output/银行联行号.xlsx`：Sheet「联行号」明细（银行名称/银行ID/联行号/机构名称）+ Sheet「**联行号不唯一**」仅列总行名称与数量

**浏览器兜底**：`scrape_bank_info(page)` / `scrape_bank_info_incremental(page)`（DOM 抓取，列索引已修正）。
**历史**：旧版按 fixed-right **行索引**取值曾整体错位（漏「支持来函机构」）；接口版以显式字段名消除该脆弱点。

---

## 十四、板块十一：勘察与录制（core/recognizer.py）

**文件**：`core/recognizer.py`（68 行）

**职责**：开发辅助——抓页面结构快照、生成站点地图、录制人工操作步骤。**不参与运行时功能**。

| 函数 | 说明 |
|---|---|
| `snapshot(page)` | 抓当前页按钮/输入框/body 文本 |
| `build_site_map(page)` | 按已知路由抓各页生成 `site_map.json` |
| `record_dispatch_steps(page)` | 录制模式：用户手动走制函，每 3 秒快照一次，控制台输 done 结束，去重保存关键帧到 `RECORDED_STEPS_FILE` |

---

## 十五、板块十二：GUI（gui/app.py）

**文件**：`gui/app.py`（905 行）

**职责**：customtkinter 主界面。暖奶油单色主题（excel-set 风格），Tabview 布局。

**配色与常量**：`BG/SURF/ACC/ACC_H/TEXT/SUB/BORDER/INPUT`（暖灰奶油色），`LOG_PREFIX` 日志前缀（无彩色符号：`完成，/失败，/提示，/进度 n/total，`）。

**核心结构**：
- `FUNCTIONS` 列表：**功能注册表**（见"扩展指南"）——**分组结构**：第 1 项「登录并保存会话」persistent 常驻顶栏；随后是分组 tab，每组含多个 `items`：
  - **发函管理** tab：批量发函（逐条制函 `on_dispatch`）+ 批量制函（一窗口多函证 `on_batch_make`）
  - **函证管理** tab：查询回函情况（`on_query`）+ 批量下载（`on_batch_download`）+ 抓取银行信息（`on_scrape`）+ 删除待提交函证（`on_delete_confirms`）
  - **函证状态** tab（独立页，`_build_status_tab`）：6 个筛选项 + 刷新（`on_status_refresh`，**无需选模板**）
  - 注：**「模板管理」tab 已移除**（去注册制）——模板即 `templates/` 下的 `*.xlsx` 文件；发函管理/函证状态的下拉框**直接列出该目录**，各页有「打开模板文件夹」按钮（`on_open_template_folder`）
  - 注：原「并行发函」（多账号）**已移除**（API 直连后无需多账号并行发函）
- `TEMPLATE_FUNCS`：两步功能（选模板→执行）的模板路径映射（dispatch/batch_make/batch_download）。
- `App.__init__`：标题（`title("")` 不显示程序名）→ 图标处理 → 字体 → 控件状态字典 → `ui_queue` → 构建顶栏/内容/日志 → `_refresh_template_menus()` 初始化模板下拉框 → `_poll_ui` 轮询。

**模板下拉框机制**（`_refresh_template_menus` / `_on_template_selected`）：
- 发函管理各 tab 的模板选择均以**下拉框**呈现（替代早期"选择模板"按钮），数据源 = `template_manager.list_templates()`。
- 所有模块的下拉框**列出全部模板**（不按类型过滤，用户会对同种模板自行编号）。

**制函方式选择器**（`BATCH_MODE_LABELS`）：**逐条制函 + 批量制函**功能行都提供「制函方式」下拉框——`API 直连（快）`（默认，走 `core/api.py`：`dispatch_make` / `batch_make`）/ `浏览器模拟（回退）`（走 `dispatcher`）。`on_dispatch` / `on_batch_make` 把 `mode`("api"/"browser") 传入 Worker。

**失败行标红**：制函（逐条/批量）完成后 `Worker` 调 `excel_io.mark_failed_rows` 把失败行在原模板标红（见板块五/七）。

**顶栏会话控件（分段）**：
- **登录按钮**（`session_login_btn`，文字随状态「登录」/「重新登录」）→ `on_login`
- **▾ 下拉**（`session_menu`，选项 `["断开登录","打开网站"]`，**不含「登录」**）→ `_on_session_action`：执行后复位为纯箭头
- **刷新**：无文字圆形箭头图标按钮（`↻`，`refresh_btn`）→ `_refresh_session`
- 状态：状态点 + 状态文字（● 已登录 / ○ 未登录）
- 断开登录（`on_logout`：二次确认 → 尽力而为 `api.logout()` + `session.clear_session()`）；打开网站（`on_open_site`：`ensure_token` 续期后用已保存会话 `open_browser(headless=False, use_saved_session=True)` 打开，最长保留 1 小时）

**启动自检提示**：顶栏标题旁小字 `自检：…`（`_start_compat_check` 启动后台自检 → `_set_compat_status` 回主线程更新；结果存 `data/compat_state.json`）。详见板块十七。

**删除待提交函证（测试清理）**：函证管理 tab 的该项 → 后台 `api.list_confirmations()` 把清单打印到日志 → 主线程 `messagebox` 二次确认（警告图标、默认「否」）→ `api.delete_confirmation` 逐条删除并显示进度。误触有确认拦截。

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

**函证状态 tab**（`_build_status_tab`，独立标签页）：
- 提供与平台「函证管理」一致的 **6 个筛选项**：函证编号 / 项目名称 / 银行名称 / 公司名称 / 提交人 / 状态（留空＝不限制）
- 「刷新状态」按钮（`on_status_refresh`）→ `Worker("status_refresh", {"filters": {...}})` → `status_manager.refresh`
- **无需选择模板**：结果按函证编号关联「制作时模板参数」（注册表）或平台详情接口取参
- 详见板块十六（core/status_manager.py）

**模板来源（去注册制）**：模板即 `templates/` 下的 `*.xlsx`；发函管理/函证状态的下拉框直接列出该目录（排除 `~$` 锁文件），各页有「打开模板文件夹」按钮（`on_open_template_folder` → `os.startfile(templates/)`）。原「模板管理」tab 与开户行识别功能**已移除**。

---

## 十六、板块十三：后台任务线程（gui/worker.py）

**文件**：`gui/worker.py`（90 行）

**职责**：`Worker(threading.Thread)` 后台执行任务，避免阻塞 GUI。

**多账号支持**：`Worker.__init__` 增加 `account: str | None = None` 参数。`_session_file()` 在 account 指定时返回 `accounts.account_session_file(account)`；`_open_browser()` 多账号时以 `browser.open_browser(storage_state=str(session_file))` 打开（独立会话），单账号保持默认行为。`_check_session(session_file)` 将账号会话文件透传给 `browser.session_status`。

**任务分发表**（新增功能在此加 elif 分支）：

| task 名 | 前置 | 执行 |
|---|---|---|
| `dispatch` | 读发函清单，校验含「询证开始/结束日期」列；`mode` 选路径 | `api.dispatch_make`（默认 API）/ `dispatcher.dispatch_batch`（浏览器回退） |
| `batch_make` | 读批量制函清单（含「询证基准日」列）+ 公共参数 sheet；`params['mode']` 选路径 | `api.batch_make`（默认，API 直连 + token 自动续期）/ `dispatcher.batch_make`（浏览器回退） |
| `query` | — | `query.query_to_excel` |
| `batch_download` | 读公司清单 | `downloader.batch_download_by_company` |
| `scrape` | — | `scraper.scrape_bank_info` |
| `status_refresh` | 筛选项（可空） | `status_manager.refresh`（拉平台函证 + 关联制作时参数/详情 + 增量输出） |

**`_check_session()`**：所有需登录任务启动前调用，missing/expired/**invalid**（会话文件损坏/不可读）抛 `RuntimeError` 阻止任务并提示重新登录。（**批量制函 API 模式例外**：改用 `api.ensure_token` 自动续期，过期 token 自动刷新，失败才提示重登。）

**API 失败自动回退**：逐条/批量制函的 API 模式，Worker 捕获 `api.ApiError`（系统性失败）后打印提示并自动改走「浏览器模拟」路径。

**失败行标红**：逐条/批量制函结束后，Worker 按结果把失败行在原模板标红（`excel_io.mark_failed_rows`）。

**线程约定**：`run()` 内所有 UI 输出必须经 `on_progress/on_done` 回调（它们在 app 层经 ui_queue 转主线程）；Worker 自身绝不直接改控件。

---

## 十七、板块十四：打包（build.py / 分发）

**文件**：`build.py`（38 行）

**打包参数**：
```
main.py --onedir --windowed
--name 'Auto Bank-Confirmation'
--icon AutoBankConfirmation.ico
--collect-all playwright / customtkinter / openpyxl   # 含 node driver 与主题资源
--add-data 逐个收集 templates/*.xlsx（排除 ~$ 锁文件，避免 Excel 打开时 PermissionError）
--exclude-module pytest/numpy/pandas/matplotlib/scipy/PIL/lxml/sqlite3  # 减体积
--clean --noconfirm
```

**分发部署**（每轮打包后的标准动作）：
1. 清 `build/ dist/` → 跑 `build.py`
2. 向 dist 补：`templates/`、`AutoBankConfirmation.ico`、`使用说明.txt`、**外置浏览器** `browsers/chromium-1234 + .links`（从 `%LOCALAPPDATA%\ms-playwright` 复制）
3. 删旧桌面版 → 复制 dist → 桌面 `Auto Bank-Confirmation\`
4. 启动验证 → git commit

**运行时路径适配**（`config.py` frozen 分支 + `browser._ensure_browser_path`）保证打包版找得到模板/浏览器/图标。

**历史 spec 文件**：早期 PyInstaller 生成物已清理（当前以 build.py 为准）。

---

## 十八、板块十五：测试与冒烟脚本

**tests/**（pytest，**22 个用例全过**，纯逻辑不触网）：
- `conftest.py`：把项目根插入 sys.path（测试须在 `bpbc-tool` 目录下运行 `pytest tests/ -q`，裸 `pytest -q` 会因 rootdir 收集卡住）
- `test_session.py`：session 模块 token 存取、has_session
- `test_excel_io.py`：read_rows / write_result / 缺文件
- `test_template_manager.py`：模板注册表增删查、类型识别、开户行解析/写入追加（新增，12 用例）

**probe/gui_smoke.py**：GUI 冒烟测试（工具面板风格、功能 tab 可触达、模板下拉框、制函方式、模板管理、登录可用）。早期勘察脚本（batch_make_*、batch_download_map*、bank_*、login_* 等）已清理。**不进分发**。

**probe/l3_batch_apply.py / l3_batch_make.py**：API 直连原型（最小闭环 / 整批，支持 `--count`、`--unique`、`--dry-run`），用于接口抓包与联调。**不进分发**。

---

## 十九、板块十六：函证状态管理（core/status_manager.py）

**职责**：以「制作函证时的模板参数」为基础，关联平台函证状态，增量同步到独立文件。**无需选择模板**。

**数据流**：
1. 制作函证成功后，`record_results(results, rows)` 把 **`函证编号 → 制作时模板参数`** 写入注册表 `data/confirm_registry.json`（以编号为键；旧格式「账号→{serial}」加载时自动迁移）。
2. 刷新：`refresh(filters)` 按平台「函证管理」筛选项拉取（`api.list_all_confirmations`），逐条按编号关联：
   - 命中注册表 → 来源「模板(制函记录)」（快）
   - 未命中 → **调详情接口取参**（`api.detail_params`：账号 SM4 解密 + 企业/项目/银行/联行号/开户行/省市/地址/内部备注/询证基准日）→ 来源「模板(平台取参)」
   - 详情失败 → 来源「平台历史」
3. 输出 `output/函证状态/函证状态.xlsx`（模板列 + 提取字段 + 来源 + 最后更新），**不覆盖模板**。

**六个筛选项**（对应平台函证管理上方筛选，留空＝不限制）：
| 筛选项 | 生效方式 |
|---|---|
| 函证编号 / 公司名称(`enterpriseName`) / 提交人(`applicationorName`) | 服务端（列表接口参数；列表响应**不返回**提交人、企业返回打码名，客户端比对会失效，故必须走服务端） |
| 项目名称 / 银行名称 / 状态 | 客户端包含匹配（状态支持名称或编码；界面「状态」为下拉选择枚举） |

**增量同步**：平台新增→追加；字段有变化→更新；无变化→跳过（保留「最后更新」）；平台已删除→同步移除。

**字段映射**（对齐列表接口 `/confirm/office/list` 实际返回字段，抓包核实）：
- 函证编号 `upstreamEventSerialNo`、状态 `confirmationSysStatusName`、制作时间 `createTime`、
  模板格式 `templateTypeName`、社会信用代码 `socialCreditCode`、渠道 `channelCnName`。
- ⚠️ 列表接口**不返回**「提交人/提交时间/回函时间/审核时间」（这些只在详情/流转接口），
  故导出的状态列不再包含它们，避免恒空列误导。

**性能**：全量刷新逐条调详情（约 0.23s/条，~290 条 ≈ 66s）；用筛选可大幅提速。

---

## 二十、板块十七：平台兼容性自检（core/compat.py）

**职责**：运行时核对平台前端是否变化，必要时"先同步再制函"，结果写入状态文件 + 顶栏提示。

**原理**：
- **前端指纹** = 站点 HTML 引用的 JS bundle 文件名（含内容哈希，平台发版即变）→ 存 `data/compat_state.json`。
- 指纹变化时，扫描 bundle 核对 **API 写入契约标记** `WRITE_MARKERS`（写入端点 `/v1/confirm/office/batchApply`、请求字段 `applyItemVoList`/`authPayAccount`/`confirmationSysStatus`、密文前缀 `#ENC#`）+ `config.SM4_KEY`：
  - 全部齐备 → 写入契约未变，可正常写入（API 可用）；
  - 任一处缺失/密钥变 → 写入可能已变，**改用「浏览器模拟」**（前端自身加密，天然同步）。

**触发（两级）**：
- **程序启动**（免登录）：前端指纹 + 写入契约自检 → 顶栏 `自检：…`。仅抓公开 HTML/bundle，不需登录。
- **登录后**：**写入自检**（`api.probe_write`：试写 1 条测试函证并**立即删除**）→ 顶栏 `写入自检：正常/异常`，真实验证"能否写入"。

**返回 / 持久化**：`check()` 返回 `{changed, key_ok, use_browser, note, missing}`，并写入 `data/compat_state.json`。

**界面**：顶栏两个小提示：`自检：正常/前端已更新（密钥未变）/前端已变，建议浏览器模式/无法访问，未检查`、`写入自检：正常/异常`。

**成本**：启动自检正常仅 1 次约 935 字节请求；仅前端变化时才下载 bundle 核对（约 4s）。异常不阻断业务。

---

## 二十一、关键机制速查

| 机制 | 位置 | 一句话 |
|---|---|---|
| 登录态 = localStorage JWT | browser.py | 5 分钟过期、活动续期；session.json 持久化 |
| 登录检测用 page.evaluate | gui/app.py on_login | SPA hash 路由下 page.url 不实时同步 |
| 干净会话登录 | browser.open_browser | use_saved_session=False 防过期 token 干扰 |
| 多账号注册表 | core/accounts.py | accounts.json：账号→会话文件+三功能模板绑定 |
| 多账号独立会话 | browser.session_status(session_file) | 每账号 data/sessions/<名>.json，互不覆盖 |
| 多账号并行 | gui/app.py on_multi_run | 每账号独立 Worker + 独立 context，一键运行（下拉框选功能） |
| GUI 线程安全 | gui/app.py ui_queue + _poll_ui | Worker 只入队，主线程轮询 |
| 条件等待替代 sleep | dispatcher._wait_for | 元素可见即继续，性能与稳定性双赢 |
| 批量制函分批 20 | dispatcher/api | 平台单窗口卡片上限 |
| API 直连制函 | core/api.py batch_make | 直接调 batchApply，0.24s/条，替代 DOM 点击 |
| 账号 SM4 加密 | core/sm4.py | #ENC# + SM4-ECB/PKCS7，密钥来自前端(公开、可轮换) |
| token 自动续期 | api.refresh_token / ensure_token | 会话过期时 POST /v1/token/refresh，响应头 Authorization 取新 token 写回 |
| 制函方式可选 | gui/app.py BATCH_MODE_LABELS | API 直连（快）/ 浏览器模拟（回退） |
| 只保存不提交 | dispatcher/api | 不点平台「提交」，安全边界 |
| SM4 密钥位置 | core/config.py SM4_KEY | 密钥集中在 config，附「公开/可轮换」说明 |
| API 失败回退 L1 | gui/worker.py 捕获 api.ApiError | 系统性失败且无成功记录时自动切浏览器模式 |
| 断开登录 | gui/app.py on_logout + session.clear_session | 二次确认后清本地会话，便于重新登录 |
| 删除待提交函证 | api.delete_confirmation | POST /confirm/office/delete，GUI 二次确认防误触 |
| 函证状态管理 | core/status_manager.py | 按编号关联「制作时参数」或平台详情，增量输出 output/函证状态/函证状态.xlsx |
| 函证详情取参 | api.detail_params | 详情取账号(SM4解密)+全部模板参数，无需模板文件 |
| 函证状态六筛选 | status_manager.refresh(filters) | 编号/公司/提交人服务端；项目/银行/状态客户端 |
| 并行发函已移除 | — | API 直连后无需多账号并行发函 |
| 平台兼容性自检 | core/compat.py | 启动时比对前端指纹；密钥变则改用浏览器模式；顶栏提示 + 状态文件 |
| API 写入契约自检 | compat.WRITE_MARKERS | 前端变化时核对写入端点/字段/密钥，缺一即改用浏览器 |
| 写入自检（试写） | api.probe_write | 登录后试写 1 条并立即删除，真实验证能否写入 |
| 逐条制函走接口 | api.dispatch_make | 每行 1 条；公共区取平台默认回函信息 |
| 批量制函容错 | api.batch_make | 整批被拒→逐条提交，剔除"过不去"的条目继续 |
| 失败行标红原模板 | excel_io.mark_failed_rows | 制函后把失败行整行标红到原模板 |
| 打开网站 | gui/app.py on_open_site | 续期后用已保存会话打开平台查看 |
| 银行信息接口抓取 | scraper.scrape_bank_info_api | openInfo/bankInfo/list + detail(规则原文) + cnaps；按更新时间增量 |
| 联行号双表 | output/银行联行号.xlsx | Sheet「联行号」明细 + 「联行号不唯一」（仅总行名 + 数量） |
| 模板即文件夹 | core/template_manager.py | templates/ 下 xlsx 即模板，无需注册；各页「打开模板文件夹」 |
| 顶栏会话分段 | gui/app.py session_login_btn + session_menu | 登录按钮 + ▾（仅断开登录/打开网站，不含登录） |
| 打包分发 | build.py + 手动补齐 | onedir exe + templates/browsers/ico/说明（复制整个文件夹分发） |
| 增量下载 | downloader + download_state.json | 已下 ids 记录，全下则跳过 |
| 增量抓取 | scraper + bank_info_cache.json | 按更新时间复用（联行号 + 业务规则） |
| hwnd = GetParent(winfo_id) | gui/app.py 图标处理 | winfo_id 是子窗口，图标消息要发顶层 |
| DPI 声明 | main.py | 建窗前调用，防 150% 缩放下模糊 |

---

## 二十二、扩展指南：如何新增一个功能板块

给其他 Agent / 开发者的**最小步骤**。以新增「导出回函明细表」为例（假设平台已有对应页面）。

### 步骤 1：core 层实现（以 query.py 为模板）
- 在 `core/` 新建或扩展模块，接收 `page` 参数，返回结果；涉及页面抓取用 `browser.goto` + `eval_on_selector_all`，等待用 `dispatcher._wait_for` 模式。
- 需要 Excel 结果 → 复用 `excel_io.write_result`。

### 步骤 2：注册到 GUI（改 gui/app.py）
在 `FUNCTIONS` 列表末尾或合适分组内加一项。**分组结构**：顶栏登录项 persistent 常驻；分组 tab 用 `items` 列表承载多个功能：
```python
{
    "nav": "函证管理",
    "tab": "函证管理",
    "items": [
        {
            "title": "导出回函明细",
            "desc": "……",
            "action": "开始执行",
            "handler": "on_export_detail",   # App 上新增同名方法
        },
    ],
},
```
无模板项 → 不带 `"template"` 键（按钮区直接渲染执行按钮）；有模板 → 带 `"template"` 键并同步加 `TEMPLATE_FUNCS` 映射（模板选择走下拉框 `_refresh_template_menus`）。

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
