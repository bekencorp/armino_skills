---
name: open-armino-config
description: >-
  打开 armino_ai_coding.env 可视化配置面板（本地网页表单，支持中文 / English 切换），
  用分组表单一次性、带校验地查看和填写所有 armino skills 的共享配置：目标芯片、
  SDK 路径、当前方案/工程、串口、烧录器、日志等。按字段增量写回 armino_ai_coding.env，
  保留注释、不覆盖整文件。当用户提到"打开配置面板"、"配置面板"、"可视化配置"、
  "配置 armino"、"编辑 armino_ai_coding.env"、"改配置"、"open config panel"、"config panel"、
  "切换烧录/串口/芯片配置"时使用；其它 armino skill 缺配置时也应优先调用它。
license: Apache-2.0
---

# Armino 配置面板（open-armino-config）

所有 armino skills 共享工作空间根目录的 `armino_ai_coding.env`。本面板提供一个**本地网页表单**，
让用户一次性、带校验地查看与填写全部配置，代替逐项追问或手改文件。

- 纯 Python 标准库实现，**无第三方依赖**；仅监听 `127.0.0.1`，随机端口。
- 按字段**增量写回** `armino_ai_coding.env`（复刻各脚本的 `write_env_field` 约定），保留注释，绝不整文件覆盖。
- 界面支持**中文 / English** 切换（右上角按钮，记忆选择，默认跟随浏览器语言）。
- 留空的字段表示"不修改"，保留 env 中已有值。

## 何时使用

- 用户直接要求"打开配置面板 / 改配置 / 配置 armino / 编辑 armino_ai_coding.env"。
- 任何其它 armino skill（download / create / build / flash / view）发现配置缺失或需要用户补充时，
  **优先**调用本面板，而不是逐项 AskQuestion；仅在无浏览器/图形环境时才回退到追问或让用户手改 `armino_ai_coding.env`。

## 启动方式

### 方式一：让 Agent 打开（推荐）

直接说"打开配置面板"（可指定分组，如"打开烧录配置"）。Agent 会运行下面的脚本。

### 方式二：工作空间根目录一键入口（最方便，推荐用户手动启动）

**首次通过 Agent（或方式三的脚本）打开配置时，`open_config.py` 会按当前系统在工作空间根目录只生成一份便捷入口**，之后即可免去进入 skills 深层目录：

- Linux / macOS：生成 `armino_ai_coding_config.sh` → 以后 `./armino_ai_coding_config.sh`
- Windows：生成 `armino_ai_coding_config.cmd` → 以后**双击** `armino_ai_coding_config.cmd`

生成的入口是**薄转发**（可安全删除或提交）：生成时直接把 `open-armino-config/open_config.py` 的路径**烘焙**进去（在 workspace 内用相对路径，在 workspace 外用绝对路径），并通过 `WORKSPACE_DIR` 对准根目录的 `armino_ai_coding.env`，参数与方式三完全一致。每次打开面板都会按当前实际路径重新生成：内容一致则不动，open-armino-config 位置变化时自动重写更新。

> 交付含义：**交付只需给出 `armino_skills` 目录本身**，无需额外附带根入口——客户第一次打开配置时它会按其操作系统自动落地到工作空间根目录。

### 方式三：直接调用 skill 内脚本（唯一跨平台入口）

所有平台统一调用同一个 Python 入口 `open_config.py`（纯标准库，无需 WSL/Git Bash/PowerShell）：

**Linux / macOS**：

```bash
python3 .cursor/skills/armino_skills/open-armino-config/open_config.py
```

**Windows**（`py` 优先，其次 `python`）：

```powershell
py .cursor\skills\armino_skills\open-armino-config\open_config.py
```

入口会启动本地服务、自动打开浏览器，并打印访问 URL（形如 `http://127.0.0.1:<port>`）。

### 参数

| 参数 | 说明 |
|------|------|
| `--focus <group>` | 打开时定位到指定分组：`chip` / `sdk` / `bkfil` / `flash` / `log` |
| `--oneshot` | 保存或取消后服务自动退出（供 skill 阻塞等待后继续）；保存退出码 0，取消退出码 2 |
| `--port <n>` | 指定端口（默认随机） |
| `--no-browser` | 不自动打开浏览器，仅打印 URL（远程/无图形环境时用） |
| `--workspace <dir>` | 显式指定工作空间根（默认：`WORKSPACE_DIR` > 向上探测 env > cwd） |
| `--ensure-root-launcher-only` | 仅生成工作空间根便捷入口后退出（供其它 skill 复用，不起服务） |

示例：

```bash
# 直接定位到烧录配置，保存后自动退出（skill 内部调用常用）
python3 .cursor/skills/armino_skills/open-armino-config/open_config.py --focus bkfil --oneshot

# 无图形环境，仅打印 URL 由用户手动打开
python3 .cursor/skills/armino_skills/open-armino-config/open_config.py --no-browser
```

> 其它 skill 在自身目录内调用时使用相对路径：`python3 ../open-armino-config/open_config.py --focus <group> --oneshot`。

## 分组与字段

字段定义集中在 `schema.json`（含中英双语 `label` / `help` / `note`），分为 4 组：

| 分组（focus） | 内容 |
|---------------|------|
| `chip` | 目标芯片 `CHIP`（bk7258 / bk7259，决定 SDK 源、TAG 前缀、编译目标与产物路径） |
| `sdk` | `SDK_DIR`、方案/当前工程名，以及自动写入的 `SDK_TAG`（高级，只读） |
| `bkfil` | BKFIL 连接（`BKFIL_MODE`、`BKFIL_PORT`、`BKFIL_REMOTE_HOST`）；烧录与日志共用 |
| `flash` | 烧录专用参数（`FLASH_BAUDRATE` 等） |
| `log` | 日志环境级参数（`LOG_PORT` 可选覆盖、`LOG_BAUDRATE`） |

## 语言切换

- 页面右上角 `中文 / EN` 按钮切换；选择会写入浏览器 `localStorage`（`armino_panel_lang`），下次自动沿用。
- 未手动选择时，默认跟随浏览器语言：`zh*` → 中文，其它 → English。
- 切换语言不会丢失已填写但未保存的内容。

## 结果约定（供调用方 skill 解析 stdout）

- `CONFIG_PANEL_URL:<url>` — 面板访问地址。
- `CONFIG_PANEL_RESULT:saved` — 用户点了保存（`--oneshot` 下退出码 0）。
- `CONFIG_PANEL_RESULT:cancelled` — 用户取消（`--oneshot` 下退出码 2）。

## 组成

| 文件 | 作用 |
|------|------|
| `open_config.py` | **唯一跨平台入口**：定位工作空间、进程内起服务、开浏览器、按当前 OS 幂等生成工作空间根便捷入口 |
| `serve_config.py` | 本地 HTTP 服务：提供页面 / schema / 读写 env（Python 标准库，跨平台）；`run_panel()` 供 `open_config.py` 复用 |
| `web/index.html` | 配置页面（分组表单、字段联动、校验、中英切换） |
| `schema.json` | 字段定义与中英双语文案（唯一数据源） |

## 跨平台支持

- **skills 内 100% Python**：Linux / macOS / Windows 都调用同一个 `open_config.py`（纯标准库，无需 WSL/Git Bash/PowerShell），不再按平台维护多份启动脚本。
- **平台差异只剩"按当前系统生成"的一份工作空间根便捷入口**：Windows 生成 `armino_ai_coding_config.cmd`（双击），其它系统生成 `armino_ai_coding_config.sh`。该入口内容由 `open_config.py` 内联模板按 `os.name` 生成，属单一来源的生成物。
- 浏览器打开走 `webbrowser`（自动适配 `xdg-open` / `open` / Windows），URL 由服务进程内直接获知，无需再 grep stdout。
