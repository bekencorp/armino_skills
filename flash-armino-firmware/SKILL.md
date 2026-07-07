---
name: flash-armino-firmware
description: >-
  通过 BKFIL 公共能力 API 发起 ARMINO 固件烧录任务。AI/tool 上传固件后提交
  raw_task 参数数组，由 BKFIL 负责接收固件、统一独占串口仲裁、调用托管
  bk_loader、解析日志/进度并推送任务事件。
  目标芯片由 armino_ai_coding.env 的 CHIP 字段或 --chip 参数决定（默认 bk7258）。
  当用户提到"烧录固件"、"烧录 bk7258/bk7259"、"下载固件"、"flash firmware"、
  "烧录到板子"时使用。
license: Apache-2.0
---

# ARMINO 固件烧录

本 Skill 是 BKFIL 公共能力 API 客户端，只提交协议定义的 `raw_task` 任务，不直接访问串口或内部执行链路，也不启动、拉起、重启或守护 BKFIL 主程序。
本 Skill 是自包含的：协议说明和 `raw_task.args` 组装规则随 skill 存放在 `references/`，执行时不得依赖其它工程目录中的文档或源码。

## 协议参考

使用 `raw-task` / `raw` 模式前，应先读取本 skill 内置的协议参考，确认公共 API 边界和 `raw_task.args` 组装方式：

1. `references/README.md`：总体边界和职责。
2. `references/api.md`：公共 API、任务模型、事件、文件上传/下载和错误处理。
3. `references/raw-task-commands.md`：`raw_task.args` 的 `bk_loader` 子命令参数组装方式。
4. `api.md` 约束公共 API 边界；`raw-task-commands.md` 只用于组装传给 BKFIL 托管 `bk_loader` 的参数数组。

> **前置条件**：需 **BKFIL ≥ 4.1.3**（桌面烧录工具，下载地址：<https://dl.bekencorp.com/tools/bkfil/v4>）。启动 BKFIL 后其公共能力服务会**自动就绪**，无需单独启动 server。Skill 不会自行拉起 BKFIL。

协议流程：

```text
GET /v1/capabilities
POST /v1/files/upload?purpose=raw_input&name=<file>   # 输入文件型任务按需使用
POST /v1/tasks/start type=raw_task, raw_task.args=[...]
WS /v1/tasks/{task_id}/events
可选 GET /v1/files/{file_id}/download 或 GET /v1/files/download?path=...
可选 POST /v1/tasks/{task_id}/cancel
```

## 功能点

- `scan`：检查 BKFIL 公共能力 API、`raw_task` / `task_events` / `file_upload` / `file_download` 能力、默认固件路径和本地配置。
- `download`：先上传固件到 BKFIL 本机缓存目录，再创建 `type=raw_task` 烧录任务，组装 `bk_loader download` 参数，并订阅任务事件直到完成或失败。`raw_task download` 是同端口 exclusive 任务，串口抢占、shared 日志挂起、句柄释放/必要时 force close、完成后恢复共享任务都由 BKFIL 统一仲裁入口处理。
- `raw-task` / `raw`：通用 `raw_task.args` 入口。AI/tool 可按 `raw-task-commands.md` 组装 `read`、`erase`、`tools getbus`、`inject_key` 等参数数组，由 BKFIL 托管 `bk_loader` 执行；脚本只负责配置、能力检查、端口一致性校验、任务启动和事件订阅，不解释各子命令语义。

## 本地 / 远程两种模式（`BKFIL_MODE`）

BKFIL 连接配置与日志 skill 共用，由配置面板 `bkfil` 分组管理。脚本内部推导 BKFIL API 地址（端口固定 `17631`）：

| 模式 | 用户配置 | 脚本内部 API 地址 |
| --- | --- | --- |
| `local`（默认） | `BKFIL_PORT` | `http://127.0.0.1:17631` |
| `remote` | `BKFIL_REMOTE_HOST` + `BKFIL_PORT` | `http://<BKFIL_REMOTE_HOST>:17631` |

远程固件不再需要 SMB / scp / 路径映射。脚本会把本地 `all-app.bin` 通过 `POST /v1/files/upload?purpose=raw_input&name=all-app.bin` 上传给 BKFIL，使用 BKFIL 返回的本机 `path` 组装 `raw_task.args` 发起烧录。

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
| `FLASH_ERASE` | 擦除策略；`none` 映射为 `--pre_erase 0`，`auto`/`bin` 映射为 `--pre_erase 1`，`all` 额外映射为 `-c` | `auto` |
| `FLASH_REBOOT` | 烧录后是否重启 | `true` |

默认固件路径：

```text
<SOLUTION_DIR>/projects/<CURRENT_PROJECT>/build/<CHIP>/<CURRENT_PROJECT>/package/all-app.bin
```

## 配置缺失时：优先打开配置面板并回填

当 `armino_ai_coding.env` 缺少必要字段，**优先**运行配置面板让用户在网页表单里填写并保存，面板会增量回填 `armino_ai_coding.env`（保留注释），保存后重试；仅在无浏览器/图形环境时才回退到 AskQuestion 或让用户手改 `armino_ai_coding.env`：

```bash
# open-armino-config 为同级 Skill，跨平台统一用 open_config.py（Windows 用 py/python 调用；详见 open-armino-config）
python3 "<SKILL_DIR>/../open-armino-config/open_config.py" --focus bkfil --oneshot
```

常见缺失场景：

- `BKFIL_PORT` 为空：未指定 BKFIL 所在机器上的串口。
- `MISSING_REMOTE_CONFIG`（remote 模式缺 `BKFIL_REMOTE_HOST`）：打开配置面板 `bkfil` 分组填写远程主机。
- BKFIL 不可达：BKFIL 未启动、地址错误或 Windows 防火墙未放行 `17631`。

CLI 传参（`--mode` / `--remote-host` / `--port` / `--baudrate` 等）同样会经脚本回填对应字段。

## 使用方式

> 脚本默认从当前工作目录读取 `armino_ai_coding.env`，需在工作空间根运行，或用 `--workspace` 指定。（`<SKILL_DIR>` 为本 skill 目录）

```bash
python3 "<SKILL_DIR>/scripts/flash_adapter.py" --action scan

# 本机 BKFIL 烧录（BKFIL_MODE=local 或留空）
python3 "<SKILL_DIR>/scripts/flash_adapter.py" --action download --port COM8

# 局域网远程 BKFIL 烧录（回写 BKFIL_MODE=remote、BKFIL_REMOTE_HOST）
python3 "<SKILL_DIR>/scripts/flash_adapter.py" --action download --remote-host 192.168.1.20 --port COM8

# 通用 raw_task：读取 0x0-0x100 flash 区域（输出路径必须是 BKFIL 所在机器可访问的本机路径）
python3 "<SKILL_DIR>/scripts/flash_adapter.py" --action raw-task --port COM8 \
  --raw-args-json '["read","-p","COM8","-o","D:/dump","-f","read-com8.bin@0x0-0x100"]'

# 也可把 raw args 放在 --raw-args 后，每个 option/value 独立传入
python3 "<SKILL_DIR>/scripts/flash_adapter.py" --action raw-task --port COM8 \
  --raw-args read -p COM8 -o D:/dump -f read-com8.bin@0x0-0x100
```

## 参数速查

| 参数 | 说明 |
| --- | --- |
| `--action` | `scan` / `download` / `raw-task` / `raw` |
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
| `--raw-args-json` | JSON 字符串数组，作为 `raw_task.args` 原样提交给 BKFIL 托管的 `bk_loader` |
| `--raw-args` | `--raw-args` 后面的剩余参数作为 `raw_task.args`；不要包含 `python`、`bk_loader.py` 或可执行文件路径 |

## 错误处理

- 无法连接 BKFIL 或 `state=unavailable` 时停止，并输出 `HINT:` 行（含 BKFIL 下载地址 <https://dl.bekencorp.com/tools/bkfil/v4>）：
  - **local 模式**：让用户确认**本机 BKFIL 已启动**（≥ 4.1.3）。
  - **remote 模式**：让用户确认**远程机器上的 BKFIL 已启动**、`BKFIL_REMOTE_HOST` 正确、端口 17631 可达。
  - Skill 不会自行启动 BKFIL。
- `raw_task`、`task_events`、`file_upload` 或 `file_download` 能力不可用时停止。`download` 需要 `file_upload`；输出型 `raw-task` 的读取产物可通过 BKFIL 返回的 artifact / `download_url`，或 `GET /v1/files/download?path=...` 取回。
- 固件上传失败时停止；不得改用 SMB/scp/路径映射绕过 BKFIL 上传接口。
- 通用 `raw-task` 模式只接受 `raw_task.args` 参数数组，不允许把 `python`、`bk_loader.py`、`bk_loader.exe` 当作参数开头；`raw_task.port` 必须与 `args` 中 `-p` / `--portnum` 一致。
- `PORT_BUSY`、`FILE_NOT_FOUND`、`FLASH_FAILED` 等错误原样展示给用户。
- 如果同端口已有公共日志任务、BKFIL UI 日志 tab 或其他共享串口观察者，由 BKFIL 的统一独占串口仲裁入口临时挂起并释放串口句柄；必要时该入口会 force close 目标串口，flash 任务完成并释放独占占用后，BKFIL 会尝试恢复仍处于暂停态的共享观察者。AI/tool 不自行管理串口释放顺序，不调用任何租约、端口快照、串口关闭或 force close 接口。
- 如果 BKFIL 返回 `PORT_BUSY`，表示同端口已有不可抢占的独占任务；skill 必须停止并展示错误，不轮询抢占、不改走底层工具。
- 事件订阅优先按推导出的 API 地址 + `task_id` 拼接 `WS /v1/tasks/{task_id}/events`，返回的 `events_url` 仅作为等价备选。
- 如果事件流关闭但未收到最终事件，会查询 `GET /v1/tasks/{task_id}`；任务仍 `running` / `pending` 时重连事件流，最终态按 `completed` / `failed` / `cancelled` 处理。
- 不调用未在 `references/api.md` 定义的旧接口。
- 不调用任何 BKFIL 内部实现，不启动本地 `bk_loader`，不自行打开串口；`bk_loader` 只能由 BKFIL 托管 raw_task 启动。
