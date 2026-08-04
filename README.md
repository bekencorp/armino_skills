# Armino SDK AI 开发技能包 

**[中文](README.md) | [English](README.en.md)**

面向 LLM Agent 的 ARMINO SDK 自动化AI 开发的 Skills 集合，支持 **BK7258 / BK7259** 等芯片。用自然语言即可完成：**下载 SDK → 创建工程 → 编译 → 烧录 → 串口调试**。

遵循 [Agent Skills 规范](https://docs.claude.com/en/docs/agent-sdk/skills)（`SKILL.md` + `scripts/`），可在 Cursor、Claude Code 等兼容平台上加载。

---

## Skills 一览

| Skill | 路径 | 说明 |
|-------|------|------|
| download-armino-sdk | [download-armino-sdk/](download-armino-sdk/) | 从 Gitee/GitHub/GitLab 下载 `bk_avdk_smp` SDK |
| create-armino-project | [create-armino-project/](create-armino-project/) | 创建标准方案工程（`projects/` + `components/`） |
| build-armino-project | [build-armino-project/](build-armino-project/) | 编译工程（Docker / 本地 make） |
| flash-armino-firmware | [flash-armino-firmware/](flash-armino-firmware/) | 通过 BKFIL 烧录固件 |
| view-armino-log | [view-armino-log/](view-armino-log/) | 串口日志查看、CLI/AT 命令发送 |
| open-armino-config | [open-armino-config/](open-armino-config/) | 可视化编辑 `armino_ai_coding.env` |

---

## 快速使用

按下面顺序走一遍即可：

| 步骤 | 操作 | 说明 |
|------|------|------|
| 1. 安装编译环境 | 按芯片文档安装 | 已有环境可跳过。BK7258：[Get Started · v3.1.1](https://docs.bekencorp.com/arminodoc/bk_avdk_smp/smp_doc/bk7258/zh_CN/v3.1.1/get-started/index.html)；BK7259：[Get Started · v4.0.1](https://docs.bekencorp.com/arminodoc/bk_avdk_smp/smp_doc/bk7259/zh_CN/v4.0.1/get-started/index.html) |
| 2. 下载并启动 BKFIL | 安装 [BKFIL ≥ v4.1.3](https://dl.bekencorp.com/tools/bkfil/v4)，保持打开 | **BKFIL 必须跑在接开发板 USB 的那台机器上。** 本机开发：装在本机；**Cursor Remote SSH**（代码在 Linux、板子在 Windows）：BKFIL 装在 **Windows 本机**并保持运行，Linux 侧下面第6步设 `BKFIL_MODE=remote` |
| 3. 安装 skills | 见下方「安装」 | clone 到 Agent 的 skills 目录，或让 AI 安装 |
| 4. 下载 SDK | 对 AI 说「下载 bk7259 sdk」 | AI会自动下载sdk |
| 5. 创建工程 | 对 AI 说「新建工程」 | 基于 SDK 的 `projects/app` 生成方案工程 |
| 6. 打开配置面板 | 对 AI 说「打开配置面板」 | 配置芯片、板子串口、BKFIL 模式 / 远程主机等 |
| 7. 编译 / 烧录 / 看 log | 「编译工程」「烧录固件」「看 log」 | 也可链式下达，例如：「编译并烧录，然后看 log」 |

配置与路径会在各步骤间自动复用，无需重复配置。

---

## 典型工作流

```mermaid
flowchart LR
    A[下载 SDK] --> B[创建工程]
    B --> C[编译]
    C --> D[烧录]
    D --> E[查看日志]
    E -.调试.-> C
```

首次使用或缺配置时，Agent 会自动打开 **open-armino-config** 让你选择芯片等必选项。

---

## 本地 / 远程开发模式

烧录与串口日志经 **BKFIL**（≥ v4.1.3）公共 API 执行，支持两种连接模式（由 `armino_ai_coding.env` 的 `BKFIL_MODE` 控制）：

| 模式 | 适用场景 | 连接方式 |
|------|----------|----------|
| **local** | 板子接在本机，BKFIL 也在本机运行 | `http://127.0.0.1:<端口>`（在 17631-17640 段内发现） |
| **remote** | 代码在 Linux / SSH 远程机，板子接在另一台 PC | `http://<BKFIL_REMOTE_HOST>:<端口>`（在 17631-17640 段内发现） |

**remote 模式的优势：** 固件经 API 上传至远程 BKFIL，无需 SMB / 网络盘共享；AI 可在 Linux 服务器上编译，同时烧录、看日志指向接板的 Windows 机器。

典型场景：**Cursor Remote SSH** 连 Linux 做开发、编译，开发板 USB 接在 Windows 本机 — 设 `BKFIL_MODE=remote` 并填写 Windows 局域网 IP 即可。

---

## 共享配置 `armino_ai_coding.env`

工作空间根目录下的 `armino_ai_coding.env` 是所有 Skill 的**唯一配置来源**：芯片、SDK 路径、当前工程、BKFIL 连接、串口等。任意 Skill 写入的字段，其他 Skill 直接读取，**无需重复告诉 AI**。

**如何配置：**

| 方式 | 说明 |
|------|------|
| 对 AI 说「打开配置面板」 | Agent 启动可视化表单（推荐） |
| 运行根目录快捷入口 | 首次打开面板后按系统自动生成：Linux/macOS 为 `./armino_ai_coding_config.sh`，Windows 双击 `armino_ai_coding_config.cmd` |
| 直接编辑 env 文件 | 适合 CI 或高级用户 |

首次运行任意 Skill 时会自动创建该文件；缺必填项时 Agent 也会自动打开配置面板。

**常用字段：**

| 类别 | 字段 | 说明 |
|------|------|------|
| 芯片 | `CHIP` | 目标芯片（`bk7258` / `bk7259`），无默认值 |
| SDK / 工程 | `SDK_DIR` | SDK 根目录路径（相对路径按工作空间解析） |
| | `SOLUTION_DIR` / `CURRENT_PROJECT` | 方案目录名 / 工程名 |
| BKFIL | `BKFIL_MODE` | `local` 或 `remote` |
| | `BKFIL_PORT` / `BKFIL_REMOTE_HOST` | 板子的串口号 / 远程主机（remote 时必填） |
| 日志 | `LOG_PORT` / `LOG_BAUDRATE` | 日志串口（留空则复用 `BKFIL_PORT`） |

---

## 安装

### 方式一：手动 clone

将仓库 clone 到当前 Agent 平台的 skills 目录（推荐项目级，便于随工程版本管理）：

```bash
# 示例：Cursor 项目级
git clone https://github.com/bekencorp/armino_skills .cursor/skills/armino_skills
```

**常用 skills 目录：**

| 平台 | 项目级路径 |
|------|------------|
| Cursor | `<workspace>/.cursor/skills/` |
| Claude Code | `<workspace>/.claude/skills/` |
| OpenClaw | `<workspace>/.openclaw/skills/` |

clone 完成后目录结构应为 `<skills_dir>/armino_skills/<skill-name>/SKILL.md`。

### 方式二：交给 AI 安装

直接把 GitHub 仓库地址发给 AI，例如：

> **「请帮我安装 armino skills：https://github.com/bekencorp/armino_skills」**


---

## 依赖

| 依赖 | 用途 | 必需 |
|------|------|------|
| Python 3.6+ | 各 skill 客户端（标准库） | 是 |
| Git | 下载 SDK | 是 |
| Armino SDK 编译环境 | 编译 | 是 |
| [BKFIL ≥ v4.1.3](https://dl.bekencorp.com/tools/bkfil/v4) | 烧录 / 串口日志（启动后 API 自动就绪） | 烧录和看日志时需要 |

**编译环境安装文档：**

| 芯片 | 文档 |
|------|------|
| BK7258 | [Get Started · v3.1.1](https://docs.bekencorp.com/arminodoc/bk_avdk_smp/smp_doc/bk7258/zh_CN/v3.1.1/get-started/index.html) |
| BK7259 | [Get Started · v4.0.1](https://docs.bekencorp.com/arminodoc/bk_avdk_smp/smp_doc/bk7259/zh_CN/v4.0.1/get-started/index.html) |

---

## 维护与贡献

- 新增 Skill：`<skill-name>/SKILL.md` + `<skill-name>/scripts/`
- `SKILL.md` 需含 YAML front-matter（`name` / `description` / `license`）
- BKFIL 公共 API 协议：`shared/references/`（`flash-armino-firmware` 与 `view-armino-log` 共用，只维护一处）
- 新增芯片：更新 README 支持矩阵，并适配整体工作流Skills

---

## 许可证

[Apache License 2.0](LICENSE)
