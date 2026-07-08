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

所有 armino skills 共享工作空间根目录的 `armino_ai_coding.env`。本面板通过本地网页表单查看与填写配置。

- 仅监听 `127.0.0.1`，随机端口。
- 按字段增量写回 `armino_ai_coding.env`，保留注释，不整文件覆盖。
- 留空的字段表示"不修改"，保留 env 中已有值。

## 面向客户的沟通

面向不懂内部实现的最终客户，启动面板 / 报结果时：

1. **先解释再动作**：开面板前，一句话说清「要填/改哪些配置、为什么」。
2. **给可点的入口**：把面板地址（`CONFIG_PANEL_URL:`）以「请在浏览器打开填写并保存」一句交给客户；无图形环境用 `--no-browser` 并告知需手动打开。
3. **不外抛原始输出**：`CONFIG_PANEL_URL:` / `CONFIG_PANEL_RESULT:` 等仅供 AI 判断，对客户只讲结论（如"配置已保存"）和下一步。
4. **报错说人话**：起服务失败等错误说清「为什么、怎么办」并给可操作指引。

## 何时使用

- 用户直接要求"打开配置面板 / 改配置 / 配置 armino / 编辑 armino_ai_coding.env"。
- 任何其它 armino skill（download / create / build / flash / view）发现配置缺失或需要用户补充时，
  **优先**调用本面板；仅在无浏览器/图形环境时才回退到追问或让用户手改 `armino_ai_coding.env`。

## 启动方式

### 方式一：工作空间根目录入口

`open_config.py` 会按当前系统在工作空间根目录生成一份便捷入口：

- Linux / macOS：生成 `armino_ai_coding_config.sh` → 以后 `./armino_ai_coding_config.sh`
- Windows：生成 `armino_ai_coding_config.cmd`

### 方式二：直接调用 skill 内脚本

统一调用 Python 入口 `open_config.py`：

**Linux / macOS**：

```bash
python3 "<SKILL_DIR>/open_config.py" --workspace <工作空间根>
```

**Windows**（`py` 优先，其次 `python`）：

```powershell
py "<SKILL_DIR>\open_config.py" --workspace <工作空间根>
```

入口会启动本地服务、自动打开浏览器，并打印访问 URL。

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
# 直接定位到烧录配置，保存后自动退出
python3 "<SKILL_DIR>/open_config.py" --workspace <工作空间根> --focus bkfil --oneshot

# 无图形环境，仅打印 URL
python3 "<SKILL_DIR>/open_config.py" --workspace <工作空间根> --no-browser
```

> 其它 skill 在自身目录内调用时使用相对路径并传入 workspace：`python3 ../open-armino-config/open_config.py --workspace <工作空间根> --focus <group> --oneshot`。

## 分组与字段

字段定义集中在 `schema.json`，分为 5 组：

| 分组（focus） | 内容 |
|---------------|------|
| `chip` | 目标芯片 `CHIP`（bk7258 / bk7259，决定 SDK 源、TAG 前缀、编译目标与产物路径） |
| `sdk` | `SDK_DIR`、方案/当前工程名、`ARMINO_BASH_PATH`（仅 Windows 面板可见），以及自动写入的 `SDK_TAG` |
| `bkfil` | BKFIL 连接（`BKFIL_MODE`、`BKFIL_PORT`、`BKFIL_REMOTE_HOST`）；烧录与日志共用 |
| `flash` | 烧录专用参数（`FLASH_BAUDRATE` 等） |
| `log` | 日志环境级参数（`LOG_PORT` 可选覆盖、`LOG_BAUDRATE`） |

## 结果约定（供调用方 skill 解析 stdout）

- `CONFIG_PANEL_URL:<url>` — 面板访问地址。
- `CONFIG_PANEL_RESULT:saved` — 用户点了保存（`--oneshot` 下退出码 0）。
- `CONFIG_PANEL_RESULT:cancelled` — 用户取消（`--oneshot` 下退出码 2）。

## 组成

| 文件 | 作用 |
|------|------|
| `open_config.py` | 定位工作空间、起服务、开浏览器、生成工作空间根便捷入口 |
| `serve_config.py` | 本地 HTTP 服务：提供页面 / schema / 读写 env；`run_panel()` 供 `open_config.py` 复用 |
| `web/index.html` | 配置页面（分组表单、字段联动、校验、中英切换） |
| `schema.json` | 字段定义与中英双语文案（唯一数据源） |
