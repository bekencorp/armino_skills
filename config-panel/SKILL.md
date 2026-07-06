---
name: config-panel
description: >-
  打开 armino_ai_coding.env 可视化配置面板（本地网页表单，支持中文 / English 切换），
  用分组表单一次性、带校验地查看和填写所有 armino skills 的共享配置：目标芯片、
  SDK 路径、当前方案/工程、串口、烧录器、日志等。按字段增量写回 armino_ai_coding.env，
  保留注释、不覆盖整文件。当用户提到"打开配置面板"、"配置面板"、"可视化配置"、
  "配置 armino"、"编辑 armino_ai_coding.env"、"改配置"、"open config panel"、"config panel"、
  "切换烧录/串口/芯片配置"时使用；其它 armino skill 缺配置时也应优先调用它。
license: Apache-2.0
---

# Armino 配置面板（config-panel）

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

**首次通过 Agent（或方式三的脚本）打开配置时，会自动在工作空间根目录按当前系统生成一个便捷入口**，之后即可免去进入 skills 深层目录：

- Linux / macOS：运行 `open_config.sh` 时自动生成 `armino_ai_coding_config.sh` → 以后 `./armino_ai_coding_config.sh`
- Windows：运行 `open_config.ps1` 时自动生成 `armino_ai_coding_config.cmd` → 以后**双击** `armino_ai_coding_config.cmd`

生成的入口是**薄转发**（幂等：已存在则不覆盖，可安全删除或提交），会自动定位本 skill 的 `config-panel` 并通过 `WORKSPACE_DIR` 对准根目录的 `armino_ai_coding.env`，参数与方式三一致（Windows 用 PowerShell 风格，如 `-Focus bkfil -Oneshot`）。

> 交付含义：**交付只需给出 `armino_skills` 目录本身**，无需额外附带根入口——客户第一次打开配置时它会自动落地到客户的工作空间根目录。

### 方式三：直接调用 skill 内脚本

**Linux / macOS**（bash）：

```bash
bash .cursor/skills/armino_skills/config-panel/open_config.sh
```

**Windows**（原生 PowerShell，无需 WSL/Git Bash）：

```powershell
powershell -ExecutionPolicy Bypass -File .cursor\skills\armino_skills\config-panel\open_config.ps1
```

或直接**双击** `config-panel\open_config.cmd`（内部以 Bypass 策略调用 `open_config.ps1`，免去执行策略/签名困扰）。

三种入口都会启动本地服务并自动打开浏览器，同时打印访问 URL（形如 `http://127.0.0.1:<port>`）。

### 参数

| 参数 | 说明 |
|------|------|
| `--focus <group>` | 打开时定位到指定分组：`chip` / `sdk` / `bkfil` / `flash` / `log` |
| `--oneshot` | 保存或取消后服务自动退出（供 skill 阻塞等待后继续）；保存退出码 0，取消退出码 2 |
| `--port <n>` | 指定端口（默认随机） |
| `--no-browser` | 不自动打开浏览器，仅打印 URL（远程/无图形环境时用） |

> Windows 的 `open_config.ps1` / `open_config.cmd` 使用 PowerShell 风格参数：
> `-Focus <group>` / `-Oneshot` / `-Port <n>` / `-NoBrowser`（功能与上表一一对应）。

示例：

```bash
# 直接定位到烧录配置，保存后自动退出（skill 内部调用常用）
bash .cursor/skills/armino_skills/config-panel/open_config.sh --focus bkfil --oneshot

# 无图形环境，仅打印 URL 由用户手动打开
bash .cursor/skills/armino_skills/config-panel/open_config.sh --no-browser
```

> 其它 skill 在自身目录内调用时使用相对路径：`bash ../config-panel/open_config.sh --focus <group> --oneshot`。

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
| `open_config.sh` | 启动入口（Linux/macOS，bash）：定位工作空间与 `armino_ai_coding.env`、拉起服务、自动开浏览器 |
| `open_config.ps1` | 启动入口（Windows，PowerShell）：与 `open_config.sh` 等价，无需 WSL/Git Bash |
| `open_config.cmd` | Windows 双击入口：以 Bypass 策略调用 `open_config.ps1`，参数原样透传 |
| `serve_config.py` | 本地 HTTP 服务：提供页面 / schema / 读写 env（Python 标准库，跨平台） |
| `web/index.html` | 配置页面（分组表单、字段联动、校验、中英切换） |
| `schema.json` | 字段定义与中英双语文案（唯一数据源） |

## 跨平台支持

- **Linux / macOS**：`open_config.sh` 原生可用。
- **Windows**：`open_config.ps1`（或双击 `open_config.cmd`）原生可用，无需 WSL/Git Bash。
- 三个入口共用同一份 `serve_config.py`（纯 Python 标准库）与 `web/index.html`，行为一致。
