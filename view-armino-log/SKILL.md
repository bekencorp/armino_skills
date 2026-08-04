---
name: view-armino-log
description: >-
  通过 BKFIL 公共能力 API 启动 ARMINO 串口日志任务并订阅任务事件。
  AI/tool 不直接打开串口，只提交 serial_log 任务意图，由 BKFIL 负责串口打开、
  读取、写入、格式化和资源清理。支持日志查看、CLI/AT 写入、expect、过滤和落盘。
  当用户提到"看 log"、"串口日志"、"查看日志"、"monitor serial"、"发 CLI 命令"、
  "发 AT 命令"、"串口发命令"、"触发 xxx 命令"时使用。
license: Apache-2.0
---

# ARMINO 串口日志

本 Skill 是 BKFIL 公共能力 API 客户端，只提交协议定义的 `serial_log` 任务意图，不直接访问串口或内部执行链路，也不启动、拉起、重启或守护 BKFIL 主程序。
协议说明存放在仓库 `shared/references/`，与本 skill 同属 `armino_skills` 仓库；不得依赖仓库外的 BKFIL 源码或其它工程目录。若同端口同时存在 `raw_task` 独占任务，以 BKFIL 的统一串口仲裁事件为准；本 skill 只展示挂起/恢复事实，不自行关闭或重开底层串口。

## 面向客户的沟通

面向不懂内部实现的最终客户，执行命令 / 开面板 / 报结果时：

1. **先解释再动作**：开面板或跑脚本前，一句话说清「做什么、为什么、需要你做什么」。
2. **少追问**：能自动发现或用配置面板补齐的（串口、路径）不逐项文字追问；需客户定夺的用带说明的选项一次问清。
3. **不外抛原始输出**：`SCAN_xxx:`、`DETAILS:{...}` 等仅供 AI 判断，对客户只讲结论和下一步；但串口日志正文（RX/TX）本就是客户要看的，照常展示。
4. **报错说人话**：说清「哪一步、为什么、怎么办」，把错误码 / 状态事件翻成人话并给可操作指引。

## 协议参考

使用本 skill 前，应先读取仓库共享协议参考，确认公共 API 边界和 `serial_log` 任务行为：

1. `../shared/references/README.md`：总体边界和职责。
2. `../shared/references/api.md`：公共 API、`serial_log` 任务模型、日志写入、事件、取消和错误处理。

协议流程：

```text
GET /v1/capabilities
POST /v1/tasks/start type=serial_log
WS /v1/tasks/{task_id}/events
可选 POST /v1/log/{task_id}/write
POST /v1/tasks/{task_id}/cancel
```

## 功能点

- `scan`：检查 BKFIL 公共能力 API 和 `serial_log` / `task_events` 能力。
- `view`：创建串口日志任务并订阅 `task_log` 事件。
- `send`：通过 `POST /v1/log/{task_id}/write` 写入 CLI/AT 命令。
- `expect`：在接收日志中等待指定正则。
- `filter`：按 TAG、级别、正则过滤显示。
- `log-file`：保存 RX/TX 到日志文件，支持多次 append 聚合。
- `baudrate_changed`：展示 BKFIL 串口服务推送的实际生效波特率变化。
- `task_suspended` / `task_resuming` / `task_resumed`：展示同端口独占任务导致的临时挂起与恢复；这些事件不是失败或取消，skill 必须继续订阅事件流。
- `disconnected`：展示串口物理断开/句柄失效事件，并结束当前日志任务。
- `interactive`：从 stdin 读取命令并写入日志任务。

## 配置字段（持久化 env）

| 字段 | 说明 | 默认值 |
| --- | --- | --- |
| `BKFIL_MODE` / `BKFIL_REMOTE_HOST` / `BKFIL_PORT` | 与烧录 skill 共用；配置面板 `bkfil` 分组 | 未设置 mode 时视为 `local` |
| `LOG_PORT` | 串口（BKFIL 所在机器上）；留空则使用 `BKFIL_PORT` | 空 |
| `LOG_BAUDRATE` | 串口波特率 | `115200` |
| `LOG_MESSAGE_LANG` | 状态码解释语言，`zh` / `en` | `zh` |

## 任务级参数（每次 CLI 传入，禁止写入 armino_ai_coding.env）

| 参数 | 说明 | 默认 |
| --- | --- | --- |
| `--filter-tag` | TAG 白名单，逗号分隔 | 不过滤 |
| `--filter-level` | 级别 `DEBUG` / `INFO` / `WARN` / `ERROR` | 全部 |
| `--grep` | 正则过滤 | 无 |
| `--log-file` | 指定日志文件路径 | `<workspace>/logs/<timestamp>_<port>.log` |
| `--line-ending` | CLI/AT 命令行结束符 `crlf` / `lf` / `cr` | `crlf` |
| `--no-save` | 不落盘 | 落盘 |
| `--duration` / `--expect` / `--send` 等 | 见参数速查 | — |

**Agent 约定**：过滤、落盘路径、行结束符等场景相关参数必须通过 CLI 传入，**禁止**用 StrReplace 写入 `armino_ai_coding.env`。

示例：

```bash
# WiFi 调试
python3 "<SKILL_DIR>/scripts/log_adapter.py" --workspace <工作空间根> --filter-tag wifi,wpas --duration 30

# 发 AT 命令
python3 "<SKILL_DIR>/scripts/log_adapter.py" --workspace <工作空间根> --send "AT+VER?" --line-ending crlf --expect "OK|ERROR" --timeout 5

# 保存 crash 日志
python3 "<SKILL_DIR>/scripts/log_adapter.py" --workspace <工作空间根> --log-file logs/crash.log --duration 60
```

## 使用方式

> 脚本按 `--workspace` > `WORKSPACE_DIR` > 向上查找 `armino_ai_coding.env` > `cwd` 的顺序定位工作空间根。Agent 默认传 `--workspace <工作空间根>`。（`<SKILL_DIR>` 为本 skill 目录）

```bash
python3 "<SKILL_DIR>/scripts/log_adapter.py" --workspace <工作空间根> --action scan
python3 "<SKILL_DIR>/scripts/log_adapter.py" --workspace <工作空间根> --port COM8 --duration 10
python3 "<SKILL_DIR>/scripts/log_adapter.py" --workspace <工作空间根> --port COM8 --send "reboot" --duration 3
python3 "<SKILL_DIR>/scripts/log_adapter.py" --workspace <工作空间根> --port COM8 --send "AT+VER?" --expect "OK|ERROR" --timeout 5
python3 "<SKILL_DIR>/scripts/log_adapter.py" --workspace <工作空间根> --port COM8 --interactive
```

## 参数速查

| 参数 | 说明 |
| --- | --- |
| `--action` | `view` / `scan` |
| `--workspace` | 工作空间根目录（优先级最高；未传时依次查 `WORKSPACE_DIR`、向上查找 env、cwd） |
| `--port` | 串口，并写回 `LOG_PORT` |
| `--baudrate` | 波特率，并写回 `LOG_BAUDRATE` |
| `--filter-tag` | TAG 白名单，逗号分隔（任务级，不写 env） |
| `--filter-level` | 级别过滤（任务级，不写 env） |
| `--grep` | 正则过滤 |
| `--no-save` | 不落盘 |
| `--duration` | 限定观察时长，秒；到期后请求取消任务 |
| `--log-file` | 指定日志文件，存在则 append |
| `--send` | 写入命令，可重复 |
| `--send-file` | 按行写入文件中的命令 |
| `--expect` | 等待响应正则 |
| `--timeout` | expect 超时，默认 `10` 秒 |
| `--inter-cmd-delay` | 多命令写入间隔，毫秒 |
| `--line-ending` | `crlf` / `lf` / `cr`（任务级，不写 env） |
| `--message-lang` | 状态码解释语言，`zh` / `en`，默认中文 |
| `--interactive` | 交互写入 stdin |
| `--send-then-exit` | 写完命令后请求取消任务并退出（未设置 expect 时生效） |
| `--no-timestamp` | 不打印时间戳 |
| `--no-direction` | 不打印 RX/TX/SYS 方向 |
| `--no-source` | 不显示 TX 来源，也不显示异常 source 标记 |

## 输出格式

```text
[15:09:59.241] TX(ai) | reboot
[15:09:59.350] RX | sys:D(238958):bk_reboot
[15:10:00.000] SYS | BAUDRATE_CHANGED:COM8:115200->2000000:by=ai:COM8 baud rate was changed to 2000000 by AI.
[15:10:00.200] SYS | TASK_SUSPENDED:COM8:running->suspended:reason=exclusive_task_requested:Serial log was suspended because an exclusive task requested the same port.
[15:10:30.200] SYS | TASK_RESUMED:COM8:resuming->running:reason=exclusive_task_released:Serial log resumed after exclusive task release.
[15:10:00.500] SYS | DISCONNECTED:COM8:stream_done:COM8 disconnected. Reopen the serial log task to continue.
[15:10:01.441] SYS | EXPECT_HIT: scan done
```

`RX` / `TX` 必须来自 BKFIL 任务事件。默认 source 显示规则：`RX` 的正常 `source=device` 不显示；`TX` 显示来源，例如 `TX(ai)`，`source=bkfil_ui` 或 `source=bkfil_internal` 统一显示为 `TX(BKFIL)`；异常事件会加 `?`，例如 `RX(bkfil_ui?)`、`TX(?)`、`TX(device?)`。可用 `--no-source` 隐藏来源和异常标记。发送命令后等待 BKFIL 返回 `direction=tx` 的 `task_log` 事件再显示 `TX`。
`task_suspended` / `task_resuming` / `task_resumed` / `baudrate_changed` / `disconnected` 是 BKFIL 系统状态事件，不属于设备 RX/TX 日志。日志文件只保存 `RX` / `TX`，`SYS` 状态行只显示在控制台。

## 错误处理

- BKFIL API 不可达或 `state=unavailable` 时停止，并提示用户先启动或恢复 BKFIL；skill 不会自行启动 BKFIL。
- `serial_log` 或 `task_events` 能力不可用时停止。
- `POST /v1/log/{task_id}/write` 返回 `CAPABILITY_NOT_SUPPORTED` 时停止写入并展示错误。
- `duration`、`expect` 命中或 Ctrl+C 时通过 `POST /v1/tasks/{task_id}/cancel` 请求 BKFIL 停止日志任务。
- `TASK_CANCELLED:<reason>` 会额外输出 `TASK_CANCELLED_EXPLAIN:<说明>`，默认中文；可通过 `--message-lang en` 或 `LOG_MESSAGE_LANG=en` 切换英文。
- 如果同端口独占任务启动，日志任务会由 BKFIL 统一独占串口仲裁入口临时挂起；该入口负责 shared 任务释放串口句柄，并在必要时 force close 目标串口。skill 会输出 `TASK_SUSPENDED` / `TASK_RESUMING` / `TASK_RESUMED` 并继续订阅事件流；skill 不自行关闭串口、不轮询抢占、不重开底层串口。
- `raw_task download` 属于同端口独占任务；日志 skill 只消费 BKFIL 推送的挂起/恢复事件，不直接调用 `bk_loader`，不尝试绕过 BKFIL 仲裁，也不调用租约、端口快照、串口关闭或 force close 接口。
- 如果同端口实际生效波特率被 BKFIL UI 或 AI/tool 切换，BKFIL 会推送 `baudrate_changed`，skill 输出 `SYS | BAUDRATE_CHANGED:<port>:<old>-><new>:by=<changed_by>:<message>`。
- 如果串口物理断开、reader 结束或底层写入失败，BKFIL 会推送 `disconnected`，skill 输出 `SYS | DISCONNECTED:<port>:<reason_code>:<message>` 并结束；用户或 AI/tool 需重新发起 `serial_log` 任务。
- 事件订阅优先按 `BKFIL_MODE` 推导出的 API 地址 + `task_id` 拼接 `WS /v1/tasks/{task_id}/events`，返回的 `events_url` 仅作为等价备选。
- 如果事件流关闭但未收到最终事件，会查询 `GET /v1/tasks/{task_id}`；任务仍 `running` / `pending` 时重连事件流，最终态按 `completed` / `failed` / `cancelled` 处理。
- 不调用未在 `../shared/references/api.md` 定义的旧接口。
- 不直接访问串口或 BKFIL 内部实现，不调用租约、端口快照、原始串口 WebSocket 或外部串口工具。
