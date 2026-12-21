# 雁字云函 · Yanzi Yunhan

> 银行函证区块链平台（BPBC）的本地桌面辅助工具 —— 在本机完成函证制作、状态汇总与回函解密。

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Platform-Windows-0078D6.svg)](#系统要求)

---

## 安全边界（请先读这一段）

**本工具只把函证「保存」为平台上的待提交草稿，绝不会点击「提交」。**

所有函证都必须由本人在平台人工复核后再提交。工具不代替任何判断，也不承担任何责任。

- 数据不出本机：除访问平台官方接口外，不向任何第三方服务器发送数据
- 登录会话仅存于本地数据目录，不上传
- 解密私钥由使用者自行保管，不随程序分发

---

---
## QQ群：1136229502（虽然应该也回答不了什么问题，暂时先留个窗口）
---

## 功能

| 标签页 | 能力 |
|---|---|
| **发函管理** | 读 Excel 清单逐条制函；支持「API 直连」与「浏览器模拟」两种制函方式；失败行自动标红原模板 |
| **函证状态** | 按平台筛选条件汇总状态，增量更新到本地表，不覆盖历史结果 |
| **函证解密** | 批量下载回函附件并按公司归档；用本机构私钥完成 SM2 + SM4 国密解密 |
| **删除函证** | 按项目导出待提交函证清单（含制作时录入的信息）→ 在 Excel 最后一列打 √ → 读回并逐条删除；仅删「待提交(事务所)」，结果导出记录 |

其他特性：

- 数据目录可自定义（安装时选、设置里改），模板 / output / 解密函证统一存放
- 内置平台兼容性自检，前端改版时提示并自动回退到浏览器模式
- 纯 Python 实现 SM3 / SM4，不依赖第三方加密库
- 应用内检查更新，一键升级
- 覆盖安装自动清理旧程序文件，数据目录不受影响

---

## 系统要求

| 项 | 要求 |
|---|---|
| 操作系统 | Windows 10 / 11（64 位） |
| 浏览器 | 系统已安装 **Google Chrome**（优先）或 **Microsoft Edge** |
| 网络 | 可访问 `https://bpbc.china-cba.net/` |
| 帐号 | 平台有效账号（平台为单设备登录） |
| Python（仅源码运行） | 3.12 及以上 |

---

## 安装

1. 从 [Releases](https://github.com/MalloyAilis/yanzi-yunhan/releases) 下载最新的 `YanziYunhan_Setup_vX.Y.Z.exe`
2. 双击运行，按向导完成：许可条款 → 安装位置 → **数据目录** → 快捷方式 → 安装
3. 把解密私钥 `privateKey.pri` 放到程序安装目录（与 `雁字云函.exe` 同级），解密功能才可用
4. 首次启动会把内置模板复制到数据目录的 `templates\` 下

> 数据目录建议放在空间充足的磁盘（如 `D:\雁字云函数据`），程序目录可以不装进系统盘。

---

## 使用

完整说明见 **[docs/使用说明.md](docs/使用说明.md)**，安装包内也附带纯文本版。

三步上手：

```
① 顶栏「登录」→ 浏览器完成平台登录
② 把模板 xlsx 放进数据目录的 templates\
③ 「发函管理」选模板 → 开始执行
```

模板有三类（`发函清单` / `批量制函` / `公司清单`），详细列名与填写规则见使用说明第六节。

---

## 从源码运行

```bash
git clone https://github.com/MalloyAilis/yanzi-yunhan.git
cd yanzi-yunhan

python -m venv .venv
.venv\Scripts\activate
pip install -r _dev/requirements.txt
pip install playwright
playwright install chromium

python main.py
```

---

## 构建安装包

依赖：Python 3.12+、[Inno Setup 6](https://jrsoftware.org/isinfo.php)、PyInstaller。

```bash
# 1. 打包为目录形态（onedir）
python _dev/build.py
# 产物：dist/雁字云函/

# 2. 编译安装包
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" _dev/installer.iss
# 产物：_dev/Output/YanziYunhan_Setup_vX.Y.Z.exe
```

发布新版本时版本号需同步 3 处：`core/config.py` 的 `APP_VERSION`、`_dev/installer.iss` 的 `MyAppVersion`、`docs/使用说明.md` 的版本号。

推送 `v*` 标签会自动触发 GitHub Actions 构建并发布：

```bash
git tag v2.0.2
git push origin main --tags
```

---

## 项目结构

```
main.py                入口（DPI 声明 + 启动兜底）
core/                  业务逻辑
  config.py            路径常量与配置
  api.py               平台接口层
  dispatcher.py        制函调度
  downloader.py        批量下载
  status_manager.py    状态汇总
  excel_io.py          模板读写
  encdec.py            国密解密入口
  sm_crypto.py         SM3 / SM4 纯 Python 实现
  browser.py           Playwright 封装
  updater.py           在线更新
gui/                   界面（customtkinter）
templates/             内置模板
_dev/                  构建脚本
docs/                  文档
```

---

## 许可证

本项目采用 **GNU Affero General Public License v3.0（AGPL-3.0）** 发布，全文见 [LICENSE](LICENSE)。

简单说明：

- ✅ 可自由使用、修改、分发，包括商业环境内部使用
- ✅ 可基于本项目开发衍生作品
- ⚠️ 分发衍生作品时，必须以 AGPL-3.0 开源全部源代码
- ⚠️ **通过网络向他人提供服务**（例如部署为 SaaS）时，也必须向使用者提供完整源码
- ⚠️ 必须保留原作者的版权声明

如需在闭源商业产品中使用，需另行取得商业授权，请联系项目作者。

---

## 版权声明

```
Copyright (C) 2026 MalloyAilis

本程序为自由软件：您可以根据自由软件基金会发布的
GNU Affero 通用公共许可证（第 3 版或您选择的任何更新版本）
的条款重新分发和/或修改本程序。

本程序分发时希望其有用，但不提供任何担保，
甚至不提供适销性或特定用途适用性的默示担保。
详见 GNU Affero 通用公共许可证。

您应该已经收到本程序附带的 GNU Affero 通用公共许可证副本。
如果没有，请访问 <https://www.gnu.org/licenses/>。
```

项目名称「雁字云函」及图标为作者所有，AGPL-3.0 **不授予商标使用权**。分发衍生作品时请使用不同的名称与图标，避免使用者混淆。

---

## 免责声明

本工具为辅助性质，不构成任何审计程序、审计证据或专业意见。

- 平台接口与页面可能随时调整，工具可能因此失效
- 所有输出（函证草稿、状态表、解密文件）**均须人工复核**
- 使用者应自行确保函证程序符合审计准则、项目约定及被审计单位授权要求
- 因平台改版、网络异常、模板填写错误、私钥管理不当等原因造成的差错、延误或损失，作者不承担赔偿责任

---

## 贡献

欢迎提交 Issue 与 Pull Request。

提交代码即表示您同意将贡献内容以 AGPL-3.0 授权给本项目。若您不同意该条款，请勿提交 Pull Request。

请注意：本项目涉及第三方平台的实际业务操作，提交代码时**不要包含**任何真实客户信息、银行账号、登录凭据或私钥。
