---
name: flash-armino-firmware
description: >-
  通过 BKFIL 公共能力 API 发起 ARMINO 固件烧录任务。AI/tool 只提交高层意图，
  由 BKFIL 负责接收固件、端口仲裁、调用内部烧录链路、解析日志/进度并推送任务事件。
  目标芯片由 armino_ai_coding.env 的 CHIP 字段或 --chip 参数决定（默认 bk7258）。
  当用户提到"烧录固件"、"烧录 bk7258/bk7259"、"下载固件"、"flash firmware"、
  "烧录到板子"时使用。
license: Apache-2.0
---

# ARMINO 固件烧录

本 Skill 是 BKFIL 公共能力 API 客户端，只提交协议定义的高层任务意图，不直接访问串口或内部执行链路，也不启动、拉起、重启或守护 BKFIL 主程序。
协议来源以 `docs/dev-notes/ai-capability/current-api/README.md` 和 `docs/dev-notes/ai-capability/current-api/api.md` 为准；如果脚本行为与协议冲突，应按 `current-api` 调整。

> **前置条件**：需 **BKFIL ≥ 4.1.3**（桌面烧录工具，下载地址：<https://dl.bekencorp.com/tools/bkfil/v4>）。启动 BKFIL 后其公共能力服务会**自动就绪**，无需单独启动 server。Skill 不会自行拉起 BKFIL。

协议流程：

```text
GET /v1/capabilities
POST /v1/files/upload?purpose=flash&name=<file>
POST /v1/tasks/start type=flash
WS /v1/tasks/{task_id}/events
可选 POST /v1/tasks/{task_id}/cancel
```

## 功能点

- `scan`：检查 BKFIL 公共能力 API、`flash` / `task_events` / `file_upload` 能力、默认固件路径和本地配置。
- `download`：先上传固件到 BKFIL 本机缓存目录，再创建 `type=flash` 烧录任务，并订阅任务事件直到完成或失败。
- `erase` / `read`：保留命令入口，但当前 `current-api/api.md` 尚未开放为公共能力任务类型，脚本会明确返回 `CAPABILITY_NOT_SUPPORTED`，不会自行推断。

## 本地 / 远程两种模式（`BKFIL_MODE`）

BKFIL 连接配置与日志 skill 共用，由配置面板 `bkfil` 分组管理。脚本内部推导 BKFIL API 地址（端口固定 `17631`）：

| 模式 | 用户配置 | 脚本内部 API 地址 |
| --- | --- | --- |
| `local`（默认） | `BKFIL_PORT` | `http://127.0.0.1:17631` |
| `remote` | `BKFIL_REMOTE_HOST` + `BKFIL_PORT` | `http://<BKFIL_REMOTE_HOST>:17631` |

远程固件不再需要 SMB / scp / 路径映射。脚本会把本地 `all-app.bin` 通过 `POST /v1/files/upload?purpose=flash&name=all-app.bin` 上传给 BKFIL，使用 BKFIL 返回的本机 `path` 发起烧录。

**Cursor Remote SSH** 场景（SSH 到 Linux 工程机，BKFIL 在 Windows 本机）：对 skill 而言 BKFIL 不在当前执行环境，应选 `remote` 并填写 Windows 机器的局域网 IP。

## 配置字段

| 字段 | 说明 | 默认值 |
| --- | --- | --- |
| `BKFIL_MODE` | BKFIL 连接模式 `local` / `remote`（与日志共用） | 未设置时视为 `local` |
| `BKFIL_REMOTE_HOST` | 远程 BKFIL 主机 IP/主机名（仅 remote） | 空 |
| `BKFIL_PORT` | BKFIL 所在机器上的串口（烧录与日志共用） | 空 |
| `CHIP` | 目标芯片 | `bk7258` |
| `SOLUTION_DIR` | 方案目录名 | 无 |
| `CURRENT_PROJECT` | 当前工程名 | 无 |
| `FLASH_BAUDRATE` | 下载波特率 | `1500000` |
| `FLASH_RESET_BAUDRATE` | 复位波特率 | `115200` |
| `FLASH_START_ADDR` | 文件起始地址 | `0x00000000` |
| `FLASH_ERASE` | 擦除策略，由 BKFIL 解释 | `auto` |
| `FLASH_REBOOT` | 烧录后是否重启 | `true` |

默认固件路径：

```text
<SOLUTION_DIR>/projects/<CURRENT_PROJECT>/build/<CHIP>/<CURRENT_PROJECT>/package/all-app.bin
```

## 配置缺失时：优先打开配置面板并回填

当 `armino_ai_coding.env` 缺少必要字段，**优先**运行配置面板让用户在网页表单里填写并保存，面板会增量回填 `armino_ai_coding.env`（保留注释），保存后重试；仅在无浏览器/图形环境时才回退到 AskQuestion 或让用户手改 `armino_ai_coding.env`：

```bash
bash .cursor/skills/armino_skills/config-panel/open_config.sh --focus bkfil --oneshot
```

常见缺失场景：

- `BKFIL_PORT` 为空：未指定 BKFIL 所在机器上的串口。
- `MISSING_REMOTE_CONFIG`（remote 模式缺 `BKFIL_REMOTE_HOST`）：打开配置面板 `bkfil` 分组填写远程主机。
- BKFIL 不可达：BKFIL 未启动、地址错误或 Windows 防火墙未放行 `17631`。

CLI 传参（`--mode` / `--remote-host` / `--port` / `--baudrate` 等）同样会经脚本回填对应字段。

## 使用方式

```bash
python .cursor/skills/armino_skills/flash-armino-firmware/scripts/flash_adapter.py --action scan

# 本机 BKFIL 烧录（BKFIL_MODE=local 或留空）
python .cursor/skills/armino_skills/flash-armino-firmware/scripts/flash_adapter.py --action download --port COM8

# 局域网远程 BKFIL 烧录（回写 BKFIL_MODE=remote、BKFIL_REMOTE_HOST）
python .cursor/skills/armino_skills/flash-armino-firmware/scripts/flash_adapter.py --action download --remote-host 192.168.1.20 --port COM8
```

也可使用薄封装：

```bash
bash .cursor/skills/armino_skills/flash-armino-firmware/scripts/flash_firmware.sh --action scan
```

## 参数速查

| 参数 | 说明 |
| --- | --- |
| `--action` | `scan` / `download` / `erase` / `read` |
| `--workspace` | 工作空间路径，默认当前目录 |
| `--chip` | 目标芯片，并写回 `CHIP` |
| `--mode` | BKFIL 连接模式 `local` / `remote`，并写回 `BKFIL_MODE` |
| `--remote-host` | 远程 BKFIL 主机，并写回 `BKFIL_MODE=remote` 与 `BKFIL_REMOTE_HOST` |
| `--port` | 串口，并写回 `BKFIL_PORT` |
| `--baudrate` | 下载波特率，并写回 `FLASH_BAUDRATE` |
| `--reset-baudrate` | 复位波特率，并写回 `FLASH_RESET_BAUDRATE` |
| `--bin` | download 使用的固件路径 |
| `--start-addr` | 文件起始地址，并写回 `FLASH_START_ADDR` |
| `--erase` | 擦除策略，并写回 `FLASH_ERASE` |
| `--reboot` / `--no-reboot` | 烧录后是否重启，并写回 `FLASH_REBOOT` |

## 错误处理

- 无法连接 BKFIL 或 `state=unavailable` 时停止，并输出 `HINT:` 行（含 BKFIL 下载地址 <https://dl.bekencorp.com/tools/bkfil/v4>）：
  - **local 模式**：让用户确认**本机 BKFIL 已启动**（≥ 4.1.3）。
  - **remote 模式**：让用户确认**远程机器上的 BKFIL 已启动**、`BKFIL_REMOTE_HOST` 正确、端口 17631 可达。
  - Skill 不会自行启动 BKFIL。
- `flash`、`task_events` 或 `file_upload` 能力不可用时停止。
- 固件上传失败时停止；不得改用 SMB/scp/路径映射绕过 BKFIL 上传接口。
- `PORT_BUSY`、`FILE_NOT_FOUND`、`FLASH_FAILED` 等错误原样展示给用户。
- 如果同端口已有公共日志任务、BKFIL UI 日志 tab 或其他共享串口观察者，由 BKFIL 的统一串口仲裁入口临时挂起并释放串口句柄；flash 任务完成并释放独占占用后，BKFIL 会尝试恢复仍处于暂停态的共享观察者。AI/tool 不自行管理串口释放顺序，不调用任何租约、端口快照或串口关闭接口。
- 如果 BKFIL 返回 `PORT_BUSY`，表示同端口已有不可抢占的独占任务；skill 必须停止并展示错误，不轮询抢占、不改走底层工具。
- 事件订阅优先按推导出的 API 地址 + `task_id` 拼接 `WS /v1/tasks/{task_id}/events`，返回的 `events_url` 仅作为等价备选。
- 如果事件流关闭但未收到最终事件，会查询 `GET /v1/tasks/{task_id}`；任务仍 `running` / `pending` 时重连事件流，最终态按 `completed` / `failed` / `cancelled` 处理。
- 不调用未在 `current-api/api.md` 定义的旧接口。
- 不调用任何 BKFIL 内部实现，不启动 `bk_loader`，不自行打开串口。
